"""The upstream judge reads its trusted stdout pipe through a buffer."""

import io
import threading

from graybench.upstream import read_judge_lines


class CountingPipe(io.RawIOBase):
    def __init__(self, data):
        self.data = memoryview(data)
        self.offset = 0
        self.reads = 0

    def readable(self):
        return True

    def readinto(self, buffer):
        self.reads += 1
        size = min(len(buffer), len(self.data) - self.offset)
        buffer[:size] = self.data[self.offset : self.offset + size]
        self.offset += size
        return size


def test_large_judge_line_needs_few_pipe_reads():
    line = b"x" * (1024 * 1024) + b"\n"
    unbuffered = CountingPipe(line)
    assert unbuffered.readline(len(line) + 1) == line
    assert unbuffered.reads > len(line) // 2  # One read per byte without a buffer.

    pipe = CountingPipe(line)
    received = []
    read_judge_lines(pipe, 4 * 1024 * 1024, received.append, threading.Event(), threading.Event())
    assert received == [line, None]
    assert pipe.reads < 100


def test_judge_lines_stop_at_the_cumulative_limit():
    pipe = CountingPipe(b"a" * 10 + b"\n" + b"b" * 10 + b"\n")
    received, exceeded = [], threading.Event()
    read_judge_lines(pipe, 15, received.append, threading.Event(), exceeded)
    assert received == [b"a" * 10 + b"\n", None]
    assert exceeded.is_set()
