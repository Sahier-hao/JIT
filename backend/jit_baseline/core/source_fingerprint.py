"""用于运行身份识别的源码指纹。

模块按导入路径解析，而不是按相对调用模块的文件路径解析，因此把模块移入领域包不会改变训练代码来源指纹的计算方式。
"""
import hashlib
from importlib import import_module
from pathlib import Path


def source_hash(module_path: str) -> str:
    module = import_module(module_path)
    return hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()


def source_hashes(mapping: dict[str, str]) -> dict[str, str]:
    return {name: source_hash(module_path) for name, module_path in mapping.items()}
