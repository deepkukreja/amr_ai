#!/usr/bin/env python3
"""H.264 fixture. Stdout carries video, stdin accepts numbered bitrate changes."""

import argparse
import os
import signal
import sys
import time
from threading import Thread

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bitrate", type=int, required=True)
    parser.add_argument("--preview-profile", action="store_true")
    parser.add_argument("--raw-i420", help="Loop packed 640x360 I420 frames at 15 fps")
    args = parser.parse_args()
    if not 1 <= args.bitrate <= 2000:
        parser.error("Choose a bitrate between 1 and 2000 kb/s")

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
    pipeline = Gst.parse_launch(
        source +
        f"x264enc name=encoder bitrate={args.bitrate} tune=zerolatency speed-preset=ultrafast "
        "threads=1 key-int-max=15 vbv-buf-capacity=150 byte-stream=true ! "
        "video/x-h264,profile=baseline,stream-format=byte-stream,alignment=au ! fdsink fd=1 sync=false"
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

    def push_recorded_frame(appsrc, _size):
        nonlocal index
        pixels = recording.read(frame_bytes)
        if not pixels:
            recording.seek(0)
            pixels = recording.read(frame_bytes)
        buffer = Gst.Buffer.new_wrapped(pixels)
        buffer.pts = Gst.util_uint64_scale(index, Gst.SECOND, 15)
        index += 1
        buffer.duration = Gst.util_uint64_scale(index, Gst.SECOND, 15) - buffer.pts
        appsrc.emit("push-buffer", buffer)

    if recording is not None:
        pipeline.get_by_name("recording").connect("need-data", push_recorded_frame)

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
        if pipeline.get_state(0).state != Gst.State.PLAYING:
            print("Encoder is not playing", file=sys.stderr, flush=True)
            return
        encoder.set_property("bitrate", kbps)
        pick_profile(kbps)
        print(f"bitrate {request_id} {encoder.get_property('bitrate')} pid {os.getpid()}", file=sys.stderr, flush=True)

    def read_requests():
        for line in sys.stdin:
            try:
                request_id, kbps = map(int, line.split())
                if request_id < 1 or not 1 <= kbps <= 2000:
                    raise ValueError
            except ValueError:
                print("Invalid bitrate request", file=sys.stderr, flush=True)
                continue
            GLib.idle_add(set_bitrate, request_id, kbps)
        GLib.idle_add(loop.quit)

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
