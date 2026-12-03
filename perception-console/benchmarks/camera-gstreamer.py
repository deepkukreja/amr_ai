#!/usr/bin/env python3
"""Generated H.264 fixture. Stdout carries video, stdin accepts numbered bitrate changes."""

import argparse
import os
import signal
import sys
from threading import Thread

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bitrate", type=int, required=True)
    args = parser.parse_args()
    if not 1 <= args.bitrate <= 2000:
        parser.error("Choose a bitrate between 1 and 2000 kb/s")

    Gst.init(None)
    plugin = os.environ.get("RBW_GST_X264_PLUGIN")
    if plugin:
        Gst.Plugin.load_file(plugin)
    pipeline = Gst.parse_launch(
        "videotestsrc is-live=true pattern=smpte ! video/x-raw,format=I420,width=640,height=360,framerate=15/1 ! "
        f"x264enc name=encoder bitrate={args.bitrate} tune=zerolatency speed-preset=ultrafast "
        "threads=1 key-int-max=15 vbv-buf-capacity=150 byte-stream=true ! "
        "video/x-h264,profile=baseline,stream-format=byte-stream,alignment=au ! fdsink fd=1 sync=false"
    )
    encoder = pipeline.get_by_name("encoder")
    if not encoder.find_property("bitrate").flags & Gst.PARAM_MUTABLE_PLAYING:
        raise RuntimeError("The installed encoder cannot change bitrate in PLAYING")
    loop = GLib.MainLoop()
    failed = False

    def set_bitrate(request_id, kbps):
        if pipeline.get_state(0).state != Gst.State.PLAYING:
            print("Encoder is not playing", file=sys.stderr, flush=True)
            return
        encoder.set_property("bitrate", kbps)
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
    result = pipeline.set_state(Gst.State.PLAYING)
    try:
        if result == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Could not start the video fixture")
        Thread(target=read_requests, daemon=True).start()
        loop.run()
    finally:
        pipeline.set_state(Gst.State.NULL)
        bus.remove_signal_watch()
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
