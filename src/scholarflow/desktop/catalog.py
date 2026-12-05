"""Models the desktop app knows how to download. Add an entry here to ship a new model."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelSpec:
    name: str  # also the llama-server model id and the file stem
    url: str
    sha256: str
    size: int  # bytes
    label: str

    @property
    def filename(self) -> str:
        return f"{self.name}.gguf"


DEFAULT_MODEL = ModelSpec(
    name="scholarflow-qwen3.5-0.8b-sft-v2-Q4_K_M",
    url=(
        "https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf/resolve/main/"
        "scholarflow-qwen3.5-0.8b-sft-v2-Q4_K_M.gguf"
    ),
    sha256="5900cfa5e36a522ccecca9332e013dfdff42cc7cd4bcb7bb8cbc65f58f116a14",
    size=534_701_856,
    label="ScholarFlow 0.8B (EN→VI)",
)
