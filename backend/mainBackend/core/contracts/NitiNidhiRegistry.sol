// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title NitiNidhi certificate registry
/// @notice Records when a batch of certificates (a Merkle root of their leaves) was issued, and which certificates
///         (leaves) were revoked. Only hashes are stored: no names, no Aadhaar numbers, nothing personal.
///         leaf = keccak256(credentialHash || pdfHash); parents hash their two children in sorted order.
contract NitiNidhiRegistry {
    address public immutable issuer;
    mapping(bytes32 => uint64) public anchoredAt;  // batch root => block time it was recorded (0 = never)
    mapping(bytes32 => uint32) public batchSize;   // batch root => how many certificates it holds
    mapping(bytes32 => uint64) public revokedAt;   // certificate leaf => block time it was revoked (0 = not revoked)

    event Anchored(bytes32 indexed root, uint32 count, uint64 at);
    event Revoked(bytes32 indexed leaf, bytes32 reason, uint64 at);

    error NotIssuer();
    error AlreadyRecorded();

    modifier onlyIssuer() {
        if (msg.sender != issuer) revert NotIssuer();
        _;
    }

    constructor() {
        issuer = msg.sender;
    }

    function anchor(bytes32 root, uint32 count) external onlyIssuer {
        if (anchoredAt[root] != 0) revert AlreadyRecorded();
        anchoredAt[root] = uint64(block.timestamp);
        batchSize[root] = count;
        emit Anchored(root, count, uint64(block.timestamp));
    }

    /// @param reason a short code (e.g. "revoked"), never a person's details
    function revoke(bytes32 leaf, bytes32 reason) external onlyIssuer {
        if (revokedAt[leaf] != 0) revert AlreadyRecorded();
        revokedAt[leaf] = uint64(block.timestamp);
        emit Revoked(leaf, reason, uint64(block.timestamp));
    }

    function isRevoked(bytes32 leaf) external view returns (bool) {
        return revokedAt[leaf] != 0;
    }

    /// @notice Does `proof` lead from `leaf` to `root`?
    function verify(bytes32[] calldata proof, bytes32 root, bytes32 leaf) public pure returns (bool) {
        bytes32 h = leaf;
        for (uint256 i = 0; i < proof.length; i++) {
            bytes32 p = proof[i];
            h = h < p ? keccak256(abi.encodePacked(h, p)) : keccak256(abi.encodePacked(p, h));
        }
        return h == root;
    }

    /// @notice Everything a verifier needs in one call.
    function check(bytes32[] calldata proof, bytes32 root, bytes32 leaf)
        external
        view
        returns (bool included, uint64 recordedAt, bool revoked)
    {
        return (verify(proof, root, leaf) && anchoredAt[root] != 0, anchoredAt[root], revokedAt[leaf] != 0);
    }
}
