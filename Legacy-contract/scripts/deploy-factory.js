const { ethers, run, network } = require("hardhat");
const { developmentChains, blockConfirmation } = require("../helper-hardhat-config");
require("dotenv").config();

const EXPLORER_API_KEY = process.env.EXPLORER_API_KEY || "";

async function main() {
    const [deployer] = await ethers.getSigners();
    console.log("Deploying contracts with the account:", deployer.address);
    console.log("Account balance:", (await deployer.provider.getBalance(deployer.address)).toString());
    console.log("Network:", network.name);

    // Deploy AchievementLedger_Minimal
    console.log("Deploying AchievementLedger_Minimal..."); // <--- ĐÃ SỬA LOG
    
    // SỬA TÊN CONTRACT TẠI ĐÂY
    // Phải khớp với tên contract trong file .sol của bạn (ví dụ: achivement.sol)
    const AchievementLedger = await ethers.getContractFactory("AchievementLedger_Minimal"); // <--- ĐÃ SỬA TÊN CONTRACT
    
    // SỬA BIẾN TẠI ĐÂY
    const achievementContract = await AchievementLedger.deploy(); // <--- ĐÃ SỬA BIẾN & TÊN GỌI

    await achievementContract.waitForDeployment();
    
    // SỬA BIẾN TẠI ĐÂY
    const achievementContractAddress = await achievementContract.getAddress(); // <--- ĐÃ SỬA BIẾN

    console.log("AchievementLedger_Minimal deployed to:", achievementContractAddress); // <--- ĐÃ SỬA LOG
    console.log("Transaction hash:", achievementContract.deploymentTransaction().hash); // <--- ĐÃ SỬA BIẾN

    // Wait for block confirmations before verification
    if (!developmentChains.includes(network.name) && EXPLORER_API_KEY) {
        const confirmations = blockConfirmation[network.name] || 6;
        console.log(`Waiting for ${confirmations} block confirmations...`);

        // SỬA BIẾN TẠI ĐÂY
        await achievementContract.deploymentTransaction().wait(confirmations); // <--- ĐÃ SỬA BIẾN
        console.log("Block confirmations completed. Starting verification...");

        // Verify contract
        try {
            await run("verify:verify", {
                address: achievementContractAddress, // <--- ĐÃ SỬA ĐỊA CHỈ
                // SỬA ĐƯỜNG DẪN: contracts/Tên_file.sol:Tên_Contract_bên_trong
                contract: `contracts/achivement.sol:AchievementLedger_Minimal`, // <--- ĐÃ SỬA ĐƯỜNG DẪN
                constructorArguments: [],
            });
            console.log("Contract verified successfully!");
        } catch (error) {
            if (error.message.toLowerCase().includes("already verified")) {
                console.log("Contract already verified!");
            } else {
                console.log("Verification failed:", error.message);
            }
        }
    } else if (developmentChains.includes(network.name)) {
        console.log("Local network detected. Skipping verification.");
    } else {
        console.log("EXPLORER_API_KEY not found. Skipping verification.");
    }

    console.log("Deployment completed!");
    console.log("AchievementLedger_Minimal Contract Address:", achievementContractAddress); // <--- ĐÃ SỬA LOG
    
    // Ghi chú: Contract AchievementLedger_Minimal đã bỏ Ownable (chỉ dùng cho bản Minimal).
    // Nếu bạn đang dùng bản có Ownable, hãy giữ lại dòng này. 
    // Nếu bạn dùng bản Minimal (bỏ Ownable), hãy xóa dòng dưới:
    // console.log("Owner:", await achievementContract.owner()); 
}

main()
    .then(() => process.exit(0))
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });