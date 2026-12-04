#!/usr/bin/env python3
"""H.264 fixture. Stdout carries video, stdin accepts numbered bitrate changes."""

import argparse
import hashlib
import os
import re
import signal
import sys
import time
from threading import Thread

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst


SOURCE_MARKER = bytes.fromhex("c62aa989f2bd4fe7ba106b2e36f24d81")
START_CODE = re.compile(rb"\x00\x00+\x01(?=.)", re.DOTALL)


def mark_picture(data, sequence):
    rbsp = b"\x05\x18" + SOURCE_MARKER + sequence.to_bytes(8, "big") + b"\x80"
    nal = bytearray(b"\x00\x00\x00\x01\x06")
    zeros = 0
    for byte in rbsp:
        if zeros == 2 and byte <= 3:
            nal.append(3)
            zeros = 0
        nal.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    for prefix in START_CODE.finditer(data):
        if 1 <= (data[prefix.end()] & 31) <= 5:
            return data[:prefix.start()] + nal + data[prefix.start():]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bitrate", type=int, required=True)
    parser.add_argument("--preview-profile", action="store_true")
    parser.add_argument("--raw-i420", help="Loop packed 640x360 I420 frames at 15 fps")
    parser.add_argument("--trace-pictures", action="store_true", help="Trace the recorded sample behind each encoded picture")
    parser.add_argument("--source-progress", action="store_true", help="Attach the recorded source sequence to the H.264 picture")
    args = parser.parse_args()
    if not 1 <= args.bitrate <= 2000:
        parser.error("Choose a bitrate between 1 and 2000 kb/s")
    if (args.trace_pictures or args.source_progress) and not args.raw_i420:
        parser.error("Picture lineage needs a recorded I420 source")

    Gst.init(None)
    plugin = os.environ.get("RBW_GST_X264_PLUGIN")
    if plugin:
        Gst.Plugin.load_file(plugin)
    full_caps = "video/x-raw,format=I420,width=640,height=360,framerate=15/1"
    source = f"videotestsrc is-live=true pattern=smpte ! {full_caps} ! "
    frame_bytes = 640 * 360 * 3 // 2
    if args.raw_i420:
        size = os.path.getsize(args.raw_i420)
        if not size or size % frame_bytes:
            parser.error("The raw I420 file must contain complete frames")
        source = f"appsrc name=recording is-live=true block=true format=time max-bytes={frame_bytes} ! {full_caps} ! identity sync=true ! "
    if args.preview_profile:
        branch = "queue max-size-buffers=3 max-size-time=0 max-size-bytes=0 leaky=downstream"
        source += (
            f"tee name=capture capture. ! {branch} ! quality.sink_0 "
            f"capture. ! {branch} ! videorate name=sample drop-only=true ! videoscale ! "
            "video/x-raw,format=I420,width=320,height=180,framerate=15/2 ! identity name=small ! videoscale ! "
            f"videorate max-duplication-time=200000000 ! {full_caps} ! quality.sink_1 "
            "input-selector name=quality sync-streams=true sync-mode=clock cache-buffers=true drop-backwards=true ! "
        )
    sink = "fakesink sync=false" if args.source_progress else "fdsink fd=1 sync=false"
    pipeline = Gst.parse_launch(
        source +
        f"x264enc name=encoder bitrate={args.bitrate} tune=zerolatency speed-preset=ultrafast "
        "threads=1 key-int-max=15 vbv-buf-capacity=150 byte-stream=true ! "
        f"video/x-h264,profile=baseline,stream-format=byte-stream,alignment=au ! {sink}"
    )
    encoder = pipeline.get_by_name("encoder")
    selector = pipeline.get_by_name("quality")
    sampler = pipeline.get_by_name("sample")
    small = pipeline.get_by_name("small")
    if not encoder.find_property("bitrate").flags & Gst.PARAM_MUTABLE_PLAYING:
        raise RuntimeError("The installed encoder cannot change bitrate in PLAYING")
    loop = GLib.MainLoop()
    failed = False
    recording = open(args.raw_i420, "rb") if args.raw_i420 else None
    index = 0
    quality_revision = 0
    latest_capture = None
    source_mode = "advance"
    reference_clock = Gst.Caps.from_string("timestamp/x-rbw-replay") if args.trace_pictures or args.source_progress else None

    def push_recorded_frame(appsrc, _size):
        nonlocal index, latest_capture
        pts = Gst.util_uint64_scale(index, Gst.SECOND, 15)
        mode = source_mode
        if mode != "hold" or latest_capture is None:
            pixels = recording.read(frame_bytes)
            if not pixels:
                recording.seek(0)
                pixels = recording.read(frame_bytes)
            latest_capture = (pixels, pts)
        pixels, captured_at = latest_capture
        buffer = Gst.Buffer.new_wrapped(pixels)
        buffer.pts = pts
        if reference_clock is not None and mode != "unmarked":
            buffer.add_reference_timestamp_meta(reference_clock, captured_at, Gst.CLOCK_TIME_NONE)
        index += 1
        buffer.duration = Gst.util_uint64_scale(index, Gst.SECOND, 15) - buffer.pts
        appsrc.emit("push-buffer", buffer)

    if recording is not None:
        pipeline.get_by_name("recording").connect("need-data", push_recorded_frame)

    if reference_clock is not None:
        pending = {}
        pts_shift = None

        def queue_sample(_pad, info):
            buffer = info.get_buffer()
            meta = buffer.get_reference_timestamp_meta(reference_clock)
            if len(pending) >= 60:
                pending.pop(next(iter(pending)))
            pending[buffer.pts] = (meta.timestamp if meta is not None else None, quality_revision)
            return Gst.PadProbeReturn.OK

        def report_picture(_pad, info):
            nonlocal pts_shift
            buffer = info.get_buffer()
            if pts_shift is None and pending:
                pts_shift = buffer.pts - next(iter(pending))
            sample = pending.pop(buffer.pts - pts_shift, None) if pts_shift is not None else None
            data = buffer.extract_dup(0, buffer.get_size()) if args.source_progress or sample is not None else None
            tagged_sample = sample is not None and sample[0] is not None
            if args.trace_pictures and tagged_sample:
                slices = [part.rstrip(b"\x00") for part in re.split(rb"\x00\x00+\x01", data)
                          if part and (part[0] & 31) in (1, 5)]
                if len(slices) == 1:
                    digest = hashlib.sha256(slices[0]).hexdigest()
                    print(f"picture {digest} {sample[0]} {sample[1]}", file=sys.stderr, flush=True)
            if args.source_progress:
                if tagged_sample:
                    data = mark_picture(data, Gst.util_uint64_scale_round(sample[0], 15, Gst.SECOND))
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
            return Gst.PadProbeReturn.OK

        encoder.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, queue_sample)
        encoder.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, report_picture)

    def pick_profile(kbps):
        if selector is not None:
            name = "sink_1" if kbps <= 60 else "sink_0"
            selector.set_property("active-pad", selector.get_static_pad(name))

    def report_profile():
        active = selector.get_property("active-pad").get_name()
        caps = small.get_static_pad("src").get_current_caps()
        if caps is not None:
            shape = caps.get_structure(0)
            _, width = shape.get_int("width")
            _, height = shape.get_int("height")
            _, num, den = shape.get_fraction("framerate")
            millis = time.monotonic_ns() // 1_000_000
            print(f"sample {active} {sampler.get_property('out')} {width}x{height} {num}/{den} {millis}",
                  file=sys.stderr, flush=True)
        return GLib.SOURCE_CONTINUE

    def set_bitrate(request_id, kbps):
        nonlocal quality_revision
        if pipeline.get_state(0).state != Gst.State.PLAYING:
            print("Encoder is not playing", file=sys.stderr, flush=True)
            return
        encoder.set_property("bitrate", kbps)
        pick_profile(kbps)
        quality_revision = request_id
        print(f"bitrate {request_id} {encoder.get_property('bitrate')} pid {os.getpid()}", file=sys.stderr, flush=True)

    def read_requests():
        for line in sys.stdin:
            parts = line.split()
            if (args.source_progress and len(parts) == 3 and parts[0] == "source" and parts[1].isdigit()
                    and parts[2] in ("advance", "hold", "unmarked")):
                GLib.idle_add(set_source_mode, parts[1], parts[2])
                continue
            try:
                request_id, kbps = map(int, parts)
                if request_id < 1 or not 1 <= kbps <= 2000:
                    raise ValueError
            except ValueError:
                print("Invalid bitrate request", file=sys.stderr, flush=True)
                continue
            GLib.idle_add(set_bitrate, request_id, kbps)
        GLib.idle_add(loop.quit)

    def set_source_mode(request_id, mode):
        nonlocal source_mode
        source_mode = mode
        print(f"source {request_id} {mode} ready", file=sys.stderr, flush=True)

    def on_error(_bus, message):
        nonlocal failed
        failed = True
        error, _debug = message.parse_error()
        print(error.message, file=sys.stderr, flush=True)
        loop.quit()

    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect("message::error", on_error)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    pick_profile(args.bitrate)
    if selector is not None:
        GLib.timeout_add(500, report_profile)
    result = pipeline.set_state(Gst.State.PLAYING)
    try:
        if result == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Could not start the video fixture")
        Thread(target=read_requests, daemon=True).start()
        loop.run()
    finally:
        pipeline.set_state(Gst.State.NULL)
        bus.remove_signal_watch()
        if recording is not None:
            recording.close()
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
