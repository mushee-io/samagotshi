// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {ERC20Burnable} from "@openzeppelin/contracts/token/ERC20/extensions/ERC20Burnable.sol";

/// @notice Testnet-only mock. Never deploy as the production token.
contract TestSamagotshi is ERC20, ERC20Burnable, Ownable {
    constructor(uint256 supply) ERC20("Samagotshi TEST", "tSAMA") Ownable(msg.sender) {
        require(block.chainid == 84532 || block.chainid == 31337, "Testnet only");
        _mint(msg.sender, supply);
    }

    function mint(address recipient, uint256 amount) external onlyOwner {
        _mint(recipient, amount);
    }
}
