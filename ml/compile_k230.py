"""Compile the fixed ONNX graph using the K230 CPU/KPU compiler in WSL."""

import argparse
from pathlib import Path

import nncase
import numpy as np
import onnx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("onnx", type=Path)
    parser.add_argument("calibration", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--method", choices=["NoClip", "Kld"], default="NoClip")
    args = parser.parse_args()
    graph = onnx.load(args.onnx)
    onnx.checker.check_model(graph)
    opt = nncase.CompileOptions()
    opt.target = "k230"
    opt.dump_asm = False
    opt.preprocess = True
    opt.input_shape = [1, 3, 192, 256]
    opt.input_type = "uint8"
    opt.input_range = [0, 255]
    opt.input_layout = "NCHW"
    opt.output_layout = "NCHW"
    opt.mean = [123.675, 116.28, 103.53]
    opt.std = [58.395, 57.12, 57.375]
    compiler = nncase.Compiler(opt)
    compiler.import_onnx(graph.SerializeToString(), nncase.ImportOptions())
    quant = nncase.PTQTensorOptions()
    quant.calibrate_method = args.method
    data = np.load(args.calibration, allow_pickle=False)
    if data.shape[1:] != (3, 192, 256) or data.dtype != np.uint8:
        raise ValueError("expected NCHW RGB bytes")
    quant.samples_count = len(data)
    quant.set_tensor_data([[np.ascontiguousarray(x[None]) for x in data]])
    compiler.use_ptq(quant)
    compiler.compile()
    args.output.write_bytes(compiler.gencode_tobytes())
    print("wrote", args.output, args.output.stat().st_size)


if __name__ == "__main__":
    main()
