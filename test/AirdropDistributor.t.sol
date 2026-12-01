// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
import {AirdropDistributor, IBurnableToken} from "../contracts/AirdropDistributor.sol";
import {TestSamagotshi} from "../contracts/TestSamagotshi.sol";

contract AirdropDistributorTest {
    TestSamagotshi token;
    AirdropDistributor distributor;
    address constant ALICE = address(0xA11CE);
    address constant BOB = address(0xB0B);
    uint256 constant REWARD = 1000 ether;

    function setUp() public {
        token = new TestSamagotshi(10000 ether);
        distributor = new AirdropDistributor(IBurnableToken(address(token)), address(this), address(this), REWARD, 2);
        token.transfer(address(distributor), 4000 ether);
    }

    function testReferralAndTrueBurn() public {
        distributor.distribute(bytes32(uint256(1)), ALICE, address(0));
        distributor.distribute(bytes32(uint256(2)), BOB, ALICE);
        require(token.balanceOf(ALICE) == 1500 ether, "referral");
        require(token.balanceOf(BOB) == 1000 ether, "claim");
        require(token.totalSupply() == 9500 ether, "burn");
        require(token.balanceOf(address(distributor)) == 1000 ether, "balance");
    }

    function testDuplicateAndCap() public {
        distributor.distribute(bytes32(uint256(1)), ALICE, address(0));
        (bool id,) = address(distributor).call(abi.encodeCall(distributor.distribute,(bytes32(uint256(1)),BOB,address(0))));
        require(!id, "duplicate ID");
        (bool wallet,) = address(distributor).call(abi.encodeCall(distributor.distribute,(bytes32(uint256(2)),ALICE,address(0))));
        require(!wallet, "duplicate wallet");
        distributor.distribute(bytes32(uint256(2)), BOB, ALICE);
        (bool cap,) = address(distributor).call(abi.encodeCall(distributor.distribute,(bytes32(uint256(3)),address(0x123),ALICE)));
        require(!cap, "cap");
    }

    function testPauseAndUnclaimedReferrer() public {
        (bool ref,) = address(distributor).call(abi.encodeCall(distributor.distribute,(bytes32(uint256(1)),BOB,ALICE)));
        require(!ref, "unclaimed referrer");
        distributor.pause();
        (bool paused,) = address(distributor).call(abi.encodeCall(distributor.distribute,(bytes32(uint256(1)),ALICE,address(0))));
        require(!paused, "paused");
    }
}
