"""Three tiny networks that answer by brightness, written as ONNX files with nothing but Python: what they should find in a picture can
be worked out by hand.

faces: the left and the right half of the picture are each a face if bright, scored by how bright.
landmarks: each of the 68 points is the brightest spot of its part of the crop: the eyes in the upper left and right quarters, the rest below.
vectors: the crop itself, 8 rows of 16, three times.
"""

import struct

import numpy as np

SIZES = {"faces": 32, "landmarks": 64, "vectors": 64}
CELLS = 16              # of a heatmap, a side


def _number(n):
    n &= (1 << 64) - 1
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def _f(field, value):
    """One field of a protobuf message."""
    if isinstance(value, int):
        return _number(field << 3) + _number(value)
    if isinstance(value, float):
        return _number(field << 3 | 5) + struct.pack("<f", value)
    value = value.encode() if isinstance(value, str) else value
    return _number(field << 3 | 2) + _number(len(value)) + value


def _attribute(name, value):
    if isinstance(value, int):
        return _f(1, name) + _f(3, value) + _f(20, 2)
    return _f(1, name) + b"".join(_f(8, v) for v in value) + _f(20, 7)


def _node(op, inputs, output, **attributes):
    return b"".join(_f(1, i) for i in inputs) + _f(2, output) + _f(4, op) + b"".join(_f(5, _attribute(k, v)) for k, v in attributes.items())


def _tensor(name, array):
    kind = 7 if array.dtype == np.int64 else 1
    return b"".join(_f(1, d) for d in array.shape) + _f(2, kind) + _f(8, name) + _f(9, array.tobytes())


def _value(name, shape, kind=1):
    dims = b"".join(_f(1, _f(1, d)) for d in shape)
    return _f(1, name) + _f(2, _f(1, _f(1, kind) + _f(2, dims)))


def network(nodes, constants, image, outputs):
    graph = b"".join(_f(1, n) for n in nodes) + _f(2, "tiny") + b"".join(_f(5, _tensor(k, v)) for k, v in constants.items())
    graph += _f(11, _value("image", image)) + b"".join(_f(12, _value(*o)) for o in outputs)
    return _f(1, 8) + _f(7, graph) + _f(8, _f(1, "") + _f(2, 17))


def f4(value):
    return np.asarray(value, "<f4")


def faces(size=SIZES["faces"], boxes=((0.25, 0.5, 0.3, 0.6), (0.75, 0.5, 0.3, 0.6)), second=-9.0):
    """A half's score is over 0.5 when its mean is over the middle gray, or so."""
    n = len(boxes)
    return network([
        _node("AveragePool", ["image"], "halves", kernel_shape=[size, size // n], strides=[size, size // n]),
        _node("Reshape", ["halves", "shape"], "flat"), _node("Transpose", ["flat"], "turned", perm=[0, 2, 1]),
        _node("MatMul", ["turned", "gain"], "scaled"), _node("Add", ["scaled", "less"], "labels"),
        _node("Identity", ["boxes"], "dets")],
        {"shape": np.array([1, 3, n], "<i8"), "gain": f4([[4, 0], [0, 0], [0, 0]]), "less": f4([0, second]), "boxes": f4([boxes])},
        (1, 3, size, size), [("dets", (1, n, 4)), ("labels", (1, n, 2))])


def landmarks(size=SIZES["landmarks"], points=68):
    cell = size // CELLS
    mask = np.full((1, points, CELLS, CELLS), -9, "<f4")
    half = CELLS // 2
    mask[:, 36:42, :half, :half] = 0
    mask[:, 42:48, :half, half:] = 0
    mask[:, 48:, half:, :] = 0
    mask[:, :36, half:, :] = 0
    weights = np.zeros((points, 3, 1, 1), "<f4")
    weights[:, 0] = 0.229                   # so that white is 1
    return network([
        _node("AveragePool", ["image"], "cells", kernel_shape=[cell, cell], strides=[cell, cell]),
        _node("Conv", ["cells", "weights", "black"], "spots", kernel_shape=[1, 1]), _node("Add", ["spots", "mask"], "heatmaps")],
        {"weights": weights, "black": np.full(points, 0.485, "<f4"), "mask": mask}, (1, 3, size, size), [("heatmaps", (1, points, CELLS, CELLS))])


def vectors(size=SIZES["vectors"], length=384, kind=None):
    """`kind`: ONNX's number of another type of number to answer in."""
    return network([
        _node("AveragePool", ["image"], "cells", kernel_shape=[size // 8, size // 16], strides=[size // 8, size // 16]),
        _node("Reshape", ["cells", "shape"], "plain" if kind else "vector"),
        *([_node("Cast", ["plain"], "vector", to=kind)] if kind else [])],
        {"shape": np.array([1, length], "<i8")}, (1, 3, size, size), [("vector", (1, length), kind or 1)])


def write(folder, **others):
    """The three as files: {which: (path, size)}, as write_model takes them."""
    out = {}
    for which, make in (("faces", faces), ("landmarks", landmarks), ("vectors", vectors)):
        out[which] = (folder / f"{which}.tiny", SIZES[which])
        out[which][0].write_bytes(others.get(which) or make())
    return out
