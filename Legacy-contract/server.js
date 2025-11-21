// Để chạy file này, bạn cần cài đặt: npm install express ethers dotenv cors
// Sau đó chạy bằng: node server.js

const express = require('express');
const { ethers } = require('ethers');
const path = require('path');
const fs = require('fs');
require('dotenv').config(); // Load biến môi trường từ .env
const cors = require('cors');

const app = express();
app.use(cors()); // Cho phép Cross-Origin Resource Sharing
app.use(express.json()); // Middleware để phân tích body JSON

// --- CẤU HÌNH BLOCKCHAIN ---
const RPC_URL = "https://rpc.zeroscan.org";
const PRIVATE_KEY = process.env.PRIVATE_KEY; 

// ======================================================================================
// CẬP NHẬT: ĐỊA CHỈ CONTRACT ACHIEVEMENT LEDGER MỚI
// ======================================================================================
const ACHIEVEMENT_CONTRACT_ADDRESS = "0x4908b6553525bd163E60AA48C9431D769886939c"; 
const CONTRACT_NAME = "AchievementLedger_Minimal";
const CONTRACT_FILE_NAME = "achivement.sol";

// Kiểm tra Private Key ngay từ đầu
if (!PRIVATE_KEY) {
    console.error("==============================================");
    console.error("❌ LỖI KHỞI TẠO: PRIVATE_KEY không được tìm thấy. Ứng dụng dừng.");
    console.error("   Vui lòng kiểm tra file .env");
    console.error("==============================================");
    process.exit(1); 
}

// Khai báo biến toàn cục
let provider;
let wallet;
let ACHIEVEMENT_ABI;
let achievementContract; // Đổi tên biến contract object
let SENDER_ADDRESS;

// --- KHỞI TẠO VÀ XỬ LÝ LỖI KHỞI TẠO ---
async function initializeBlockchain() {
    try {
        // 1. Khởi tạo Provider và Wallet
        provider = new ethers.JsonRpcProvider(RPC_URL);
        wallet = new ethers.Wallet(PRIVATE_KEY, provider);

        // 2. Lấy ABI (Đường dẫn ABI của Contract AchievementLedger_Minimal)
        // Đảm bảo Hardhat đã biên dịch file achivement.sol
        const abiPath = path.join(__dirname, 'artifacts', 'contracts', CONTRACT_FILE_NAME, `${CONTRACT_NAME}.json`);
        
        if (!fs.existsSync(abiPath)) {
            // LỖI THƯỜNG GẶP: Chưa chạy npx hardhat compile hoặc đường dẫn sai.
            throw new Error(`File ABI không tồn tại tại đường dẫn: ${abiPath}. Đã chạy 'npx hardhat compile' chưa?`);
        }

        const abiJson = JSON.parse(fs.readFileSync(abiPath, 'utf-8'));
        ACHIEVEMENT_ABI = abiJson.abi;
        
        // 3. Khởi tạo Contract Object
        achievementContract = new ethers.Contract(ACHIEVEMENT_CONTRACT_ADDRESS, ACHIEVEMENT_ABI, wallet);
        SENDER_ADDRESS = wallet.address;

    } catch (error) {
        console.error("==============================================");
        console.error("❌ LỖI KHỞI TẠO BLOCKCHAIN (Ứng dụng đã bị dừng):");
        console.error(`   Chi tiết: ${error.message}`);
        console.error("==============================================");
        process.exit(1); 
    }
}

// ======================================================================================
// API CHÍNH: QUẢN LÝ THÀNH TỰU (ACHIEVEMENT LEDGER)
// ======================================================================================

// --- API 1: Thêm Thành tựu (Tương đương POST /api/profile/achievements) ---
// GỌI HÀM: addAchievement
app.post('/api/achievements/add', async (req, res) => {
    // Các tham số: title, type, institution, year, metadataUri
    const { title, type, institution, year, metadataUri } = req.body; 

    if (!title || !type || !institution || !year || !metadataUri) {
        return res.status(400).json({ error: "Thiếu các tham số bắt buộc (title, type, institution, year, metadataUri)" });
    }
    
    // Kiểm tra tính hợp lệ của year
    if (typeof year !== 'number' || year < 1900 || year > new Date().getFullYear() + 1) {
        return res.status(400).json({ error: "Năm (year) không hợp lệ." });
    }

    try {
        // Gọi hàm Smart Contract
        // Lưu ý: Dùng `achievementContract` thay vì `rescueContract`
        const tx = await achievementContract.addAchievement(
            title, 
            type, 
            institution, 
            year, 
            metadataUri, 
            { gasLimit: 3000000 }
        );
        const receipt = await tx.wait();

        res.status(200).json({
            message: "Thêm thành tựu thành công",
            transactionHash: receipt.hash,
            sender: SENDER_ADDRESS,
            achievementTitle: title
        });
    } catch (error) {
        console.error(`LỖI API /api/achievements/add: ${error.message}`);
        res.status(500).json({ 
            error: "Lỗi khi thêm thành tựu (Kiểm tra Gas, RPC, và Private Key)", 
            details: error.message 
        });
    }
});

// --- API 2: Truy vấn Thành tựu (Tương đương GET /api/profile/achievements) ---
// GỌI HÀM: getAchievements
// userAddress ở đây tương đương với user_id/wallet address trong logic backend của bạn
app.get('/api/achievements/:userAddress', async (req, res) => {
    const { userAddress } = req.params;

    if (!ethers.isAddress(userAddress)) {
        return res.status(400).json({ error: "Địa chỉ ví (userAddress) không hợp lệ." });
    }

    try {
        // Gọi hàm Smart Contract view (đọc dữ liệu)
        const achievements = await achievementContract.getAchievements(userAddress);
        
        // Định dạng lại kết quả Struct từ Smart Contract để dễ đọc hơn trong JSON
        const formattedAchievements = achievements.map(ach => ({
            title: ach.title,
            type: ach.achievementType,
            institution: ach.institution,
            year: Number(ach.year), // Chuyển từ BigInt/BigNumber sang Number
            image_url: ach.metadataUri, // Đổi tên thành image_url để khớp với API cũ
            created_at: Number(ach.createdAt) // Chuyển timestamp sang Number
        }));

        res.status(200).json({
            userAddress: userAddress,
            achievements: formattedAchievements
        });
        
    } catch (error) {
        console.error(`LỖI API /api/achievements/get: ${error.message}`);
        res.status(500).json({ 
            error: "Lỗi khi lấy danh sách thành tựu", 
            details: error.message 
        });
    }
});


// --- KHỞI ĐỘNG SERVER ---
const PORT = 3002;

async function startServer() {
    await initializeBlockchain();

    try {
        const network = await provider.getNetwork();
        
        console.log("==============================================");
        console.log(`✅ Đã kết nối thành công với mạng Pioné Zero. Chain ID: ${network.chainId}`);
        console.log(`   Địa chỉ gửi giao dịch (Sender): ${SENDER_ADDRESS}`);
        console.log(`   Contract ${CONTRACT_NAME}: ${ACHIEVEMENT_CONTRACT_ADDRESS}`);
        console.log(`   API đang chạy tại http://localhost:${PORT}`);
        console.log("==============================================");
        console.log("Tổng cộng 2 API Endpoint đã được khởi tạo.");
        console.log(" 1. POST /api/achievements/add");
        console.log(" 2. GET /api/achievements/:userAddress");
        console.log("==============================================");

        app.listen(PORT, () => {
            console.log(`Express server đã sẵn sàng.`);
        });
    } catch (e) {
        console.error("LỖI KHỞI TẠO SERVER:", e.message);
        console.error("Vui lòng kiểm tra RPC URL và kết nối mạng.");
        process.exit(1);
    }
}

startServer();