"""Replay one captured Gazebo obstruction through Linux speech and SSH-forwarded Fleet."""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import wave

import asyncssh


CONSOLE = Path(__file__).resolve().parents[1]
LOOPBACK = "127.0.0.1"
ACCOUNT = "fleet-test"
ACTIVE_FRAME_INTERVAL_S = 0.75


class TestForwarder(asyncssh.SSHServer):
    def __init__(self, operator, bridge_port):
        self.operator = operator
        self.bridge_port = bridge_port

    def public_key_auth_supported(self):
        return True

    def validate_public_key(self, username, key):
        return username == ACCOUNT and key == self.operator

    def connection_requested(self, dest_host, dest_port, _orig_host, _orig_port):
        if (dest_host, dest_port) != (LOOPBACK, self.bridge_port):
            raise asyncssh.ChannelOpenError(asyncssh.OPEN_ADMINISTRATIVELY_PROHIBITED, "Fleet bridge only")
        return True


def read_json(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def browser_path(node, path):
    if Path(node).suffix.lower() == ".exe":
        return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()
    return str(path)


@asynccontextmanager
async def child(log, *command, env=None):
    with log.open("wb") as output:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, cwd=CONSOLE, env=env,
        )

        async def collect():
            async for line in process.stdout:
                output.write(line)
                output.flush()

        reader = asyncio.create_task(collect())
        try:
            yield process
        finally:
            if process.returncode is None:
                process.terminate()
            await process.wait()
            await reader


async def ready(process, log, marker):
    async with asyncio.timeout(30):
        while marker not in log.read_bytes():
            if process.returncode is not None:
                raise RuntimeError(f"Child stopped before readiness. See {log}")
            await asyncio.sleep(0.1)


async def http_status(port, method):
    reader, writer = await asyncio.open_connection(LOOPBACK, port)
    try:
        writer.write(f"{method} / HTTP/1.1\r\nHost: {LOOPBACK}:{port}\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        return int((await asyncio.wait_for(reader.readline(), 10)).split()[1])
    finally:
        writer.close()
        await writer.wait_closed()


async def run(args):
    trial, output = args.trial.resolve(), args.output.resolve()
    replay = trial / "capture/replay.json"
    owner = trial / "fleet-receipt.json"
    frames = read_json(replay)["frames"]
    detected = next(frame["sequence"] for frame in frames if frame.get("obstruction"))
    cleared = next(frame["sequence"] for frame in frames if frame["sequence"] > detected and not frame.get("obstruction"))
    if args.new_capture:
        expected = json.loads(subprocess.check_output(
            [args.node, "--input-type=module", "-e", """
              import { acceptWorld } from './server/ros-stream.mjs';
              import { readFileSync } from 'node:fs';
              const frame = JSON.parse(readFileSync(0, 'utf8'));
              console.log(JSON.stringify(acceptWorld(frame)?.obstructionIncident ?? null));
            """],
            input=json.dumps(next(frame for frame in frames if frame["sequence"] == detected)), text=True, cwd=CONSOLE,
        ))
        assert expected, "The new capture does not produce a valid obstruction incident"
    else:
        expected = read_json(owner)["incident"]
    output.mkdir(parents=True, exist_ok=False)
    snapshot = output / "snapshot.json"
    host_key, operator_key, wrong_key = (asyncssh.generate_private_key("ssh-ed25519") for _ in range(3))
    cast_path = output / "fleet-receipt.json"
    voice_path = output / "voice"
    bridge_log, fleet_log, voice_log = (output / f"{name}.log" for name in ("bridge", "fleet", "voice"))
    async with AsyncExitStack() as stack:
        bridge = await stack.enter_async_context(child(
            bridge_log, args.node, "server/index.mjs",
            env={**os.environ, "RBW_PORT": str(args.bridge_port), "RBW_ROS_WORLD_FILE": str(snapshot)},
        ))
        await ready(bridge, bridge_log, f"http://{LOOPBACK}:{args.bridge_port}/".encode())
        listener = await stack.enter_async_context(await asyncssh.listen(
            LOOPBACK, 0, server_host_keys=[host_key],
            server_factory=lambda: TestForwarder(operator_key.convert_to_public(), args.bridge_port),
        ))
        ssh_port = listener.get_port()
        ssh_options = dict(port=ssh_port, username=ACCOUNT, known_hosts=([host_key.convert_to_public()], [], []),
                           agent_path=None, config=None, preferred_auth="publickey")
        try:
            async with asyncssh.connect(LOOPBACK, client_keys=[wrong_key], **ssh_options):
                raise AssertionError("SSH accepted a key outside this test")
        except asyncssh.PermissionDenied:
            pass
        connection = await stack.enter_async_context(await asyncssh.connect(
            LOOPBACK, client_keys=[operator_key], **ssh_options,
        ))
        try:
            await connection.open_connection(LOOPBACK, args.bridge_port + 1)
            raise AssertionError("SSH accepted a destination outside the Fleet bridge")
        except asyncssh.ChannelOpenError as error:
            assert error.code == asyncssh.OPEN_ADMINISTRATIVELY_PROHIBITED
        forward = await connection.forward_local_port(LOOPBACK, 0, LOOPBACK, args.bridge_port)
        stack.callback(forward.close)
        forward_port = forward.get_port()
        assert await http_status(forward_port, "GET") == 200
        assert await http_status(forward_port, "OPTIONS") == 405

        browser_env = {**os.environ, "RBW_PLAYWRIGHT_MODULE": browser_path(args.browser_node, args.playwright.resolve())}
        if Path(args.browser_node).suffix.lower() == ".exe":
            env_names = [name for name in browser_env.get("WSLENV", "").split(":") if name]
            browser_env["WSLENV"] = ":".join([*env_names, "RBW_PLAYWRIGHT_MODULE/w"])
        browser = await stack.enter_async_context(child(
            fleet_log, args.browser_node, browser_path(args.browser_node, CONSOLE / "benchmarks/check-live-obstruction.mjs"),
            str(forward_port), browser_path(args.browser_node, cast_path), "30000",
            env=browser_env,
        ))
        voice = await stack.enter_async_context(child(
            voice_log, sys.executable, "-B", "benchmarks/play_live_obstruction.py", str(voice_path),
            "--port", str(args.bridge_port), "--seconds", "45", "--kitten-model", str(args.kitten_model.resolve()),
            "--alsa-device", "null",
        ))
        await asyncio.gather(ready(browser, fleet_log, b"Fleet browser subscribed"),
                             ready(voice, voice_log, b"Waiting for new Fleet obstruction evidence"))
        for frame in frames:
            if detected - 8 <= frame["sequence"] <= cleared + 6:
                pending = snapshot.with_suffix(".next")
                pending.write_text(json.dumps(frame), encoding="utf-8")
                pending.replace(snapshot)
                # Keep publishing unique recorded sensor pairs while the model renders.
                await asyncio.sleep(ACTIVE_FRAME_INTERVAL_S if detected <= frame["sequence"] < cleared else 0.3)
        async with asyncio.timeout(30):
            codes = await asyncio.gather(browser.wait(), voice.wait())
        assert codes == [0, 0], f"See {fleet_log} and {voice_log}"

    fleet = read_json(cast_path)
    voice = read_json(voice_path / "voice-receipt.json")
    assert fleet["incident"] == expected
    assert voice["deliveries"] == [{**expected, "delivery": "simulated-live"}]
    assert fleet["reconnectSequence"] >= fleet["sequence"]
    assert fleet["oneAlert"] and fleet["cleared"] and fleet["methods"] == ["GET"]
    assert voice["evidence_cleared"] and voice["repeats_suppressed"] > 0
    assert voice["microphone_inputs"] == voice["motion_requests"] == 0
    announcement, = voice["speech"]
    assert announcement["text"] == expected["text"] and announcement["incident_id"] == expected["incident_id"]
    audio = announcement["output"]
    wav = voice_path / audio["rendered_wav"]
    assert audio["route"] == "null" and audio["sink"] == "alsa-null" and audio["backend"] == "aplay"
    assert voice["playback_submissions"] == 1
    submitted = audio["evidence_at_submission"]
    assert submitted["session"] == expected["provenance"]["session"]
    assert detected <= submitted["sequence"] < cleared and submitted["age_ms"] <= 1000
    assert audio["wav_sha256"] == digest(wav)
    with wave.open(str(wav), "rb") as pcm:
        assert audio["pcm_sha256"] == sha256(pcm.readframes(pcm.getnframes())).hexdigest()

    receipt = dict(
        capture_sha256=digest(replay), original_fleet_receipt_sha256=None if args.new_capture else digest(owner),
        incident=expected,
        speech={**announcement, "first_frame": voice["first_frame"], "repeats_suppressed": voice["repeats_suppressed"],
                "evidence_cleared": voice["evidence_cleared"]}, fleet_sequence=fleet["sequence"],
        fleet_reconnect_sequence=fleet["reconnectSequence"], fleet_one_alert=fleet["oneAlert"],
        fleet_cleared=fleet["cleared"], fleet_methods=fleet["methods"], motion_requests=voice["motion_requests"],
        microphone_inputs=voice["microphone_inputs"], paired_stamp_ms=fleet["cameraStampMs"],
        playback_submissions=voice["playback_submissions"],
        replay_pacing=dict(active_frame_interval_s=ACTIVE_FRAME_INTERVAL_S, first_clear_sequence=cleared),
        tunnel=dict(authentication="SSH Ed25519 with pinned server key", bridge=[LOOPBACK, args.bridge_port],
                    test_ssh=[LOOPBACK, ssh_port], browser_forward=[LOOPBACK, forward_port],
                    wrong_operator_key="rejected", other_destination="rejected", get_status=200, options_status=405),
    )
    (output / "jetson-fleet-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path, help="Trial directory containing capture/replay.json")
    parser.add_argument("output", type=Path, help="New local receipt directory")
    parser.add_argument("--kitten-model", type=Path, required=True)
    parser.add_argument("--playwright", type=Path, required=True)
    parser.add_argument("--node", default="node")
    parser.add_argument("--browser-node", default="node", help="Use node.exe to drive Edge from Windows under WSL")
    parser.add_argument("--bridge-port", type=int, default=4296)
    parser.add_argument("--new-capture", action="store_true", help="Use the first accepted captured incident as the reference")
    asyncio.run(run(parser.parse_args()))
