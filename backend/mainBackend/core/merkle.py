"""Merkle trees over certificates, so one blockchain transaction can record a whole batch.

leaf  = keccak256(credential hash ‖ PDF hash)  (both SHA-256, 32 bytes each): it changes if either the signed facts
        or the PDF file change.
node  = keccak256(smaller ‖ larger) of its two children (sorted pairs, the OpenZeppelin MerkleProof convention), so a
        proof is just the list of sibling hashes and the contract's verify() can check it on chain.
An odd node at the end of a level moves up unchanged.

Hashes are '0x' + 64 hex characters, as the contract and web3 use them.
"""
from eth_utils import keccak


def _b(h):
    return bytes.fromhex(h[2:] if h.startswith('0x') else h)


def _h(b):
    return '0x' + b.hex()


def leaf(credential_hash, pdf_sha256):
    return _h(keccak(_b(credential_hash) + _b(pdf_sha256)))


def _pair(a, b):
    a, b = sorted((a, b))
    return keccak(a + b)


def build(leaves):
    """(root, proofs): proofs[i] is the list of sibling hashes from leaves[i] up to the root."""
    if not leaves:
        raise ValueError('no leaves')
    level = [_b(x) for x in leaves]
    position = list(range(len(level)))  # where each leaf's ancestor sits in the current level
    proofs = [[] for _ in level]
    while len(level) > 1:
        up = []
        for i in range(0, len(level), 2):
            up.append(_pair(level[i], level[i + 1]) if i + 1 < len(level) else level[i])
        for n, pos in enumerate(position):
            sibling = pos ^ 1
            if sibling < len(level):
                proofs[n].append(_h(level[sibling]))
            position[n] = pos // 2
        level = up
    return _h(level[0]), proofs


def verify(proof, root, leaf_hash):
    h = _b(leaf_hash)
    for sibling in proof:
        h = _pair(h, _b(sibling))
    return _h(h) == root
