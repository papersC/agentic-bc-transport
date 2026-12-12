// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title MaaSSettlement
/// @notice Escrow-based atomic fare settlement and revenue sharing for
///         multi-operator, multi-leg Mobility-as-a-Service trips.
/// @dev    Balances are internal units of a tokenised dirham (1 unit = 1 fils).
///         The regulator role models the transport authority that admits
///         operators and runs the fiat on/off ramp. A tamper-evident audit
///         trail is kept as a keccak256 hash chain over all state changes.
contract MaaSSettlement {
    address public immutable regulator;
    address public immutable platform;
    uint16 public immutable feeBps;      // platform fee on each paid leg
    uint16 public immutable penaltyBps;  // compensation on a failed leg, paid from operator bond

    uint8 public constant MAX_LEGS = 8;

    enum TripState { None, Booked, Settled }

    struct Leg {
        address operator;
        uint128 amount;
        bool confirmed;
    }

    struct Trip {
        address traveller;
        TripState state;
        uint64 deadline;
        uint8 nLegs;
        uint8 nConfirmed;
        uint128 total;
    }

    mapping(address => bool) public isOperator;
    mapping(address => uint256) public balance;
    mapping(address => uint256) public bond;
    mapping(bytes32 => Trip) public trips;
    mapping(bytes32 => mapping(uint8 => Leg)) public legs;

    bytes32 public auditHead;
    uint256 public auditLength;

    // action codes for the audit chain
    uint8 constant A_CREDIT = 1;
    uint8 constant A_BOND = 2;
    uint8 constant A_BOOK = 3;
    uint8 constant A_CONFIRM = 4;
    uint8 constant A_PAY = 5;
    uint8 constant A_REFUND = 6;
    uint8 constant A_PENALTY = 7;
    uint8 constant A_WITHDRAW = 8;

    event OperatorRegistered(address indexed operator);
    event Credited(address indexed account, uint256 amount);
    event Bonded(address indexed operator, uint256 amount);
    event TripBooked(bytes32 indexed tripId, address indexed traveller, uint256 total, uint8 nLegs);
    event LegConfirmed(bytes32 indexed tripId, uint8 indexed leg, address indexed operator);
    event LegPaid(bytes32 indexed tripId, uint8 indexed leg, address indexed operator, uint256 net, uint256 fee);
    event LegRefunded(bytes32 indexed tripId, uint8 indexed leg, address indexed traveller, uint256 amount, uint256 penalty);
    event TripSettled(bytes32 indexed tripId, bytes32 auditHead);
    event Withdrawn(address indexed account, uint256 amount);

    error NotRegulator();
    error NotOperator();
    error BadTrip();
    error BadLegs();
    error Insufficient();
    error NotSettleable();

    constructor(address _platform, uint16 _feeBps, uint16 _penaltyBps) {
        require(_feeBps <= 10_000 && _penaltyBps <= 10_000, "bps");
        regulator = msg.sender;
        platform = _platform;
        feeBps = _feeBps;
        penaltyBps = _penaltyBps;
    }

    function _audit(bytes32 id, uint8 action, address who, uint256 x) internal {
        auditHead = keccak256(abi.encode(auditHead, id, action, who, x));
        unchecked { auditLength++; }
    }

    function registerOperator(address op) external {
        if (msg.sender != regulator) revert NotRegulator();
        isOperator[op] = true;
        emit OperatorRegistered(op);
    }

    /// @notice fiat on-ramp (tokenised dirham issuance), regulator only
    function credit(address account, uint256 amount) external {
        if (msg.sender != regulator) revert NotRegulator();
        balance[account] += amount;
        _audit(bytes32(0), A_CREDIT, account, amount);
        emit Credited(account, amount);
    }

    /// @notice operator locks part of its balance as a performance bond
    function postBond(uint256 amount) external {
        if (!isOperator[msg.sender]) revert NotOperator();
        if (balance[msg.sender] < amount) revert Insufficient();
        balance[msg.sender] -= amount;
        bond[msg.sender] += amount;
        _audit(bytes32(0), A_BOND, msg.sender, amount);
        emit Bonded(msg.sender, amount);
    }

    /// @notice traveller (or its agent wallet) books a negotiated multi-leg trip and escrows the fare
    function bookTrip(bytes32 tripId, address[] calldata ops, uint128[] calldata amounts, uint64 deadline) external {
        uint256 n = ops.length;
        if (n == 0 || n > MAX_LEGS || n != amounts.length) revert BadLegs();
        Trip storage t = trips[tripId];
        if (t.state != TripState.None) revert BadTrip();
        uint256 total;
        for (uint8 i = 0; i < n; i++) {
            if (!isOperator[ops[i]]) revert NotOperator();
            legs[tripId][i] = Leg(ops[i], amounts[i], false);
            total += amounts[i];
        }
        if (balance[msg.sender] < total) revert Insufficient();
        balance[msg.sender] -= total;
        t.traveller = msg.sender;
        t.state = TripState.Booked;
        t.deadline = deadline;
        t.nLegs = uint8(n);
        t.total = uint128(total);
        _audit(tripId, A_BOOK, msg.sender, total);
        emit TripBooked(tripId, msg.sender, total, uint8(n));
    }

    /// @notice operator confirms that its leg was delivered
    function confirmLeg(bytes32 tripId, uint8 i) external {
        Trip storage t = trips[tripId];
        if (t.state != TripState.Booked || i >= t.nLegs) revert BadTrip();
        Leg storage l = legs[tripId][i];
        if (l.operator != msg.sender || l.confirmed) revert NotOperator();
        l.confirmed = true;
        t.nConfirmed += 1;
        _audit(tripId, A_CONFIRM, msg.sender, i);
        emit LegConfirmed(tripId, i, msg.sender);
    }

    /// @notice atomically distribute the escrow: pay confirmed legs, refund (and compensate) unconfirmed legs.
    ///         Callable by anyone once all legs are confirmed or the deadline has passed.
    function settle(bytes32 tripId) external {
        Trip storage t = trips[tripId];
        if (t.state != TripState.Booked) revert BadTrip();
        if (t.nConfirmed < t.nLegs && block.timestamp <= t.deadline) revert NotSettleable();
        t.state = TripState.Settled;
        address trav = t.traveller;
        uint256 platformFees;
        for (uint8 i = 0; i < t.nLegs; i++) {
            Leg storage l = legs[tripId][i];
            uint256 amt = l.amount;
            if (l.confirmed) {
                uint256 fee = (amt * feeBps) / 10_000;
                balance[l.operator] += amt - fee;
                platformFees += fee;
                _audit(tripId, A_PAY, l.operator, amt);
                emit LegPaid(tripId, i, l.operator, amt - fee, fee);
            } else {
                uint256 pen = (amt * penaltyBps) / 10_000;
                uint256 b = bond[l.operator];
                if (pen > b) pen = b;
                bond[l.operator] = b - pen;
                balance[trav] += amt + pen;
                _audit(tripId, A_REFUND, trav, amt);
                if (pen > 0) _audit(tripId, A_PENALTY, l.operator, pen);
                emit LegRefunded(tripId, i, trav, amt, pen);
            }
        }
        if (platformFees > 0) balance[platform] += platformFees;
        emit TripSettled(tripId, auditHead);
    }

    /// @notice fiat off-ramp
    function withdraw(uint256 amount) external {
        if (balance[msg.sender] < amount) revert Insufficient();
        balance[msg.sender] -= amount;
        _audit(bytes32(0), A_WITHDRAW, msg.sender, amount);
        emit Withdrawn(msg.sender, amount);
    }
}
