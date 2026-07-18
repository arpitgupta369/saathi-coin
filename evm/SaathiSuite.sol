// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/*
 * SAATHI multichain suite — one file, three contracts, no imports.
 * Deploys unchanged on every EVM chain: Ethereum, Polygon, BSC, Arbitrum,
 * Base, Avalanche C-Chain, Optimism (and Tron with cosmetic tweaks).
 *
 *   SaathiToken     - SAATHI: fixed 100M utility/governance coin (18 dec)
 *   ReserveAttestor - N attesters post the bank reserve; consumers read the
 *                     MINIMUM of fresh reports (most conservative view)
 *   SINRStable      - USDT-style INR stablecoin (2 dec = paise): authorized
 *                     participants issue 1:1 against attested reserves and
 *                     redeem with a minimum + fee; owner can blacklist and
 *                     destroy blacklisted funds (as USDT does), and pause.
 */

// ------------------------------------------------------------------ ERC-20
abstract contract ERC20Base {
    string public name;
    string public symbol;
    uint8 public immutable decimals;
    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    constructor(string memory n, string memory s, uint8 d) {
        name = n;
        symbol = s;
        decimals = d;
    }

    function _beforeTransfer(address from, address to) internal view virtual {}

    function transfer(address to, uint256 value) external returns (bool) {
        return _transfer(msg.sender, to, value);
    }

    function approve(address spender, uint256 value) external returns (bool) {
        allowance[msg.sender][spender] = value;
        emit Approval(msg.sender, spender, value);
        return true;
    }

    function transferFrom(address from, address to, uint256 value)
        external
        returns (bool)
    {
        uint256 allowed = allowance[from][msg.sender];
        require(allowed >= value, "allowance too low");
        if (allowed != type(uint256).max) {
            allowance[from][msg.sender] = allowed - value;
        }
        return _transfer(from, to, value);
    }

    function _transfer(address from, address to, uint256 value)
        internal
        returns (bool)
    {
        _beforeTransfer(from, to);
        require(to != address(0), "zero recipient");
        require(balanceOf[from] >= value, "balance too low");
        unchecked {
            balanceOf[from] -= value;
            balanceOf[to] += value;
        }
        emit Transfer(from, to, value);
        return true;
    }

    function _mint(address to, uint256 value) internal {
        totalSupply += value;
        balanceOf[to] += value;
        emit Transfer(address(0), to, value);
    }

    function _burn(address from, uint256 value) internal {
        require(balanceOf[from] >= value, "burn exceeds balance");
        unchecked {
            balanceOf[from] -= value;
            totalSupply -= value;
        }
        emit Transfer(from, address(0), value);
    }
}

// ------------------------------------------------------------------ owner
abstract contract Owned {
    address public owner;
    address public pendingOwner;

    event OwnershipTransferred(address indexed from, address indexed to);

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    constructor() {
        owner = msg.sender;
    }

    /// Two-step transfer: a typo in `to` is recoverable until acceptance,
    /// because the old owner stays in control (found in review round 3).
    /// Passing address(0) deliberately cancels a pending transfer.
    function transferOwnership(address to) external onlyOwner {
        pendingOwner = to;
    }

    function acceptOwnership() external {
        require(msg.sender == pendingOwner, "not pending owner");
        emit OwnershipTransferred(owner, msg.sender);
        owner = msg.sender;
        pendingOwner = address(0);
    }
}

// ------------------------------------------------------------------ SAATHI
// Deliberately NOT Owned: the listed asset has zero admin surface — no
// mint, no pause, no blacklist, no owner. Fixed supply, burn only. This
// makes the "plain ERC-20" representation to exchanges literally true.
contract SaathiToken is ERC20Base {
    constructor(address treasury) ERC20Base("Saathi", "SAATHI", 18) {
        require(treasury != address(0), "zero treasury");
        _mint(treasury, 100_000_000e18); // fixed supply, no further minting
    }

    function burn(uint256 value) external {
        _burn(msg.sender, value);
    }
}

// -------------------------------------------------------------- attestor
contract ReserveAttestor is Owned {
    struct Report {
        uint256 value;
        uint256 ts;
    }

    uint256 public constant MAX_AGE = 1 days;
    uint256 public immutable quorum;
    address[] public attesters;
    mapping(address => bool) public isAttester;
    mapping(address => bool) private everListed; // guards duplicate pushes
    mapping(address => Report) public reports;

    event Attested(address indexed attester, uint256 value);

    constructor(uint256 q) {
        require(q >= 1, "quorum >= 1");
        quorum = q;
    }

    function setAttester(address a, bool on) external onlyOwner {
        // re-adding a removed attester must NOT push a duplicate array
        // entry, or attestedReserve() would count one report twice and a
        // single attester could fake a quorum (found in review round 1)
        if (on && !isAttester[a]) {
            isAttester[a] = true;
            if (!everListed[a]) {
                everListed[a] = true;
                attesters.push(a);
            }
        } else if (!on && isAttester[a]) {
            isAttester[a] = false;
        }
    }

    function attest(uint256 value) external {
        require(isAttester[msg.sender], "not attester");
        reports[msg.sender] = Report(value, block.timestamp);
        emit Attested(msg.sender, value);
    }

    /// Minimum of fresh reports: the most conservative honest view.
    /// Reverts unless at least `quorum` attesters have reported recently.
    function attestedReserve() external view returns (uint256) {
        uint256 fresh = 0;
        uint256 minValue = type(uint256).max;
        uint256 count = attesters.length;
        for (uint256 i = 0; i < count; i++) {
            address a = attesters[i];
            if (!isAttester[a]) continue;
            Report memory r = reports[a];
            if (r.ts == 0 || block.timestamp - r.ts > MAX_AGE) continue;
            fresh++;
            if (r.value < minValue) minValue = r.value;
        }
        require(fresh >= quorum, "attestation quorum not met");
        return minValue;
    }
}

// ------------------------------------------------------------------ SINR
contract SINRStable is ERC20Base, Owned {
    uint256 public constant MIN_REDEEM = 5_00_000 * 100; // Rs 5,00,000 (paise)
    uint256 public constant REDEEM_FEE_BPS = 10;         // 0.1%
    uint256 public constant MIN_FEE = 1_000 * 100;       // Rs 1,000 (paise)

    ReserveAttestor public immutable attestor;
    mapping(address => bool) public isAP;
    mapping(address => bool) public isBlacklisted;
    bool public paused;
    uint256 public feeRevenue; // informational: fiat kept from redemptions

    event APSet(address indexed ap, bool on);
    event Issued(address indexed ap, uint256 amount);
    event Redeemed(address indexed ap, uint256 burned, uint256 fee, uint256 wiredOut);
    event Blacklisted(address indexed account, bool on);
    event BlackFundsDestroyed(address indexed account, uint256 amount);
    event PausedSet(bool on);

    constructor(address attestor_) ERC20Base("Saathi INR", "SINR", 2) {
        require(attestor_ != address(0), "zero attestor");
        attestor = ReserveAttestor(attestor_);
    }

    // -- admin ----------------------------------------------------------
    function setAP(address ap, bool on) external onlyOwner {
        isAP[ap] = on;
        emit APSet(ap, on);
    }

    function setBlacklist(address account, bool on) external onlyOwner {
        isBlacklisted[account] = on;
        emit Blacklisted(account, on);
    }

    /// USDT's destroyBlackFunds: wipe a blacklisted account's balance.
    function destroyBlackFunds(address account) external onlyOwner {
        require(isBlacklisted[account], "not blacklisted");
        uint256 amount = balanceOf[account];
        _burn(account, amount);
        emit BlackFundsDestroyed(account, amount);
    }

    function setPaused(bool on) external onlyOwner {
        paused = on;
        emit PausedSet(on);
    }

    // -- primary market ---------------------------------------------------
    /// Mint 1:1 to the calling AP; every paisa must be covered by the
    /// attested bank reserve at the moment of issue.
    function issue(uint256 amount) external {
        require(isAP[msg.sender], "not an authorized participant");
        require(!isBlacklisted[msg.sender], "AP blacklisted");
        require(!paused, "issuance paused");
        require(amount > 0, "zero amount");
        require(
            attestor.attestedReserve() >= totalSupply + amount,
            "attested reserve below new supply"
        );
        _mint(msg.sender, amount);
        emit Issued(msg.sender, amount);
    }

    /// Burn the full amount; fiat wired out off-chain = amount - fee.
    /// Redemptions stay open during a pause (exits never close), but a
    /// blacklisted AP's funds are frozen assets — no fiat way out.
    function redeem(uint256 amount) external {
        require(isAP[msg.sender], "not an authorized participant");
        require(!isBlacklisted[msg.sender], "AP blacklisted");
        require(amount >= MIN_REDEEM, "below minimum redemption");
        uint256 fee = (amount * REDEEM_FEE_BPS) / 10_000;
        if (fee < MIN_FEE) fee = MIN_FEE;
        _burn(msg.sender, amount);
        feeRevenue += fee;
        emit Redeemed(msg.sender, amount, fee, amount - fee);
    }

    // -- transfer guard ---------------------------------------------------
    function _beforeTransfer(address from, address to) internal view override {
        require(!paused, "transfers paused");
        require(!isBlacklisted[from], "sender blacklisted");
        require(!isBlacklisted[to], "recipient blacklisted");
        // a blacklisted spender must not move third-party funds through an
        // old allowance either (found in test round 2)
        require(!isBlacklisted[msg.sender], "spender blacklisted");
    }
}
