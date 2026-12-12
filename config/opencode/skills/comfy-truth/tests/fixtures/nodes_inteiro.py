"""Fixture nodes_inteiro.py — módulo fictício ÍNTEGRO (referência de truncamento).

Fixture da forja comfy-truth (FORJA #2, newsletter proposta 2). Este arquivo
é a FONTE REFERÊNCIA do par `nodes_truncado.py`: declara 3 nós canônicos na
NODE_CLASS_MAPPINGS. O truncado é um corte de bytes DENTRO do dict que perde
o último nó (GammaNode) — o tool tem que nomear "GammaNode" cruzando o
object_info vivo + a referência, nunca inventando.

Módulo mínimo no formato ComfyUI (CATEGORY/INPUT_TYPES/RETURN_TYPES/
FUNCTION + NODE_CLASS_MAPPINGS) — importa e registra de verdade.
"""


class AlphaNode:
    CATEGORY = "fixture"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "go"

    def go(self, image):
        return (image,)


class BetaNode:
    CATEGORY = "fixture"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "go"

    def go(self, image):
        return (image,)


class GammaNode:
    CATEGORY = "fixture"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "go"

    def go(self, image):
        return (image,)


NODE_CLASS_MAPPINGS = {
    "AlphaNode": AlphaNode,
    "BetaNode": BetaNode,
    "GammaNode": GammaNode,
}
