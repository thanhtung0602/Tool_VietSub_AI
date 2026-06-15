import sys
import os
import time
import json
import re
import uuid
import asyncio
import subprocess
import shutil
import platform
import pysrt
import requests
import google.generativeai as genai
from deep_translator import GoogleTranslator
import logging
import gc
import math
from faster_whisper import WhisperModel

logging.basicConfig(
    filename="app.log",
    level=logging.ERROR,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

import edge_tts
from pydub import AudioSegment

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFileDialog, QLineEdit,
    QProgressBar, QMessageBox, QFrame, QComboBox, QCheckBox,QTabWidget
)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QSettings
from PyQt6.QtGui import QFont

# ==========================================
# BỘ QUẢN LÝ BẢN QUYỀN
# ==========================================
def get_hwid():
    try:
        if platform.system() == "Windows":
            return subprocess.check_output('wmic csproduct get uuid').decode().split('\n')[1].strip()
        else:
            return str(uuid.getnode())
    except:
        return str(uuid.getnode())

class LoginWindow(QWidget):
    login_success = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.settings = QSettings("AI_Tools", "SubtitlePro_License")
        self.initUI()

    def initUI(self):
        self.setWindowTitle('Đăng Nhập - Subtitle AI Pro')
        self.setFixedSize(400, 350)
        self.setStyleSheet("""
            QWidget { background-color: #2c3e50; color: white; }
            QLineEdit { background-color: #34495e; color: white; padding: 12px; border: 2px solid #1abc9c; border-radius: 8px; font-size: 14px;}
            QPushButton { background-color: #e74c3c; color: white; padding: 12px; border-radius: 8px; font-weight: bold; font-size: 14px;}
            QPushButton:hover { background-color: #c0392b; }
            QLabel { font-size: 13px; }
        """)
        layout = QVBoxLayout()
        layout.setContentsMargins(40, 30, 40, 30)

        title = QLabel('KÍCH HOẠT BẢN QUYỀN')
        title.setFont(QFont('Arial', 16, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("color: #f1c40f;")
        layout.addWidget(title)
        layout.addSpacing(10)

        self.hwid = get_hwid()
        lbl_hwid = QLabel(f"Mã Máy (HWID) của bạn:\n{self.hwid}")
        lbl_hwid.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_hwid.setStyleSheet("color: #bdc3c7; font-family: monospace;")
        lbl_hwid.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(lbl_hwid)
        layout.addSpacing(20)

        layout.addWidget(QLabel("Nhập License Key:"))
        self.inp_key = QLineEdit()
        self.inp_key.setPlaceholderText("VD: PRO-XXXX-XXXX-XXXX")
        self.inp_key.setText(self.settings.value("license_key", ""))
        layout.addWidget(self.inp_key)
        layout.addSpacing(20)

        self.btn_login = QPushButton("🔑 ĐĂNG NHẬP")
        self.btn_login.clicked.connect(self.check_login)
        layout.addWidget(self.btn_login)

        self.lbl_buy = QLabel('<a href="https://www.tiktok.com/@vuakhi27" style="color: #3498db; text-decoration: none;">Chưa có Key? Liên hệ Zalo/TikTok mua ngay!</a>')
        self.lbl_buy.setOpenExternalLinks(True)
        self.lbl_buy.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_buy)
        self.setLayout(layout)

    def check_login(self):
        key = self.inp_key.text().strip()
        if not key:
            QMessageBox.warning(self, "Lỗi", "Vui lòng nhập License Key!")
            return

        self.btn_login.setText("Đang kiểm tra...")
        self.btn_login.setEnabled(False)
        QApplication.processEvents()
        time.sleep(1)

        VALID_KEYS = ["PRO-123", "VIP-999", "AI-TOOL", "VUA-KHI"]
        if key in VALID_KEYS:
            self.settings.setValue("license_key", key)
            self.login_success.emit()
        else:
            QMessageBox.critical(self, "Thất bại", "Key không hợp lệ hoặc đã bị khóa trên máy khác!\nVui lòng liên hệ Admin.")
            self.btn_login.setText("🔑 ĐĂNG NHẬP")
            self.btn_login.setEnabled(True)


# ==========================================
# HELPER: KIỂM TRA TIẾNG VIỆT / TIẾNG TRUNG
# ==========================================
def is_vietnamese(text):
    """Trả về True nếu văn bản đã là tiếng Việt."""
    return bool(re.search(
        r'[áàảãạăắằẳẵặâấầẩẫậéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđĐ]',
        text.lower()
    ))

def has_chinese(text):
    """Trả về True nếu văn bản còn chứa ký tự Hán."""
    return bool(re.search(r'[\u4e00-\u9fff\u3400-\u4dbf]', text))

def apply_dictionary(text, current_topic_dict, sorted_dict_keys):
    """Áp dụng từ điển cục bộ lên văn bản đã dịch."""
    if not current_topic_dict:
        return text
    for old_word in sorted_dict_keys:
        new_word = current_topic_dict[old_word]
        text = re.sub(re.escape(old_word), new_word, text, flags=re.IGNORECASE)
    return text

def parse_translated_lines(result_text, batch):
    """
    Bóc tách kết quả dịch. Tương thích với AI lười ghi số, bôi đậm, hoặc thêm markdown.
    """
    parsed = {}
    
    # 1. Dọn dẹp rác markdown (nếu AI trả về ```text ... ```)
    result_text = re.sub(r'```[a-zA-Z]*\n?', '', result_text)
    result_text = result_text.replace('```', '')
    
    # Tách thành từng dòng
    lines = [line.strip() for line in result_text.split('\n') if line.strip()]
    
    matched_count = 0
    for line in lines:
        # Xóa dấu bôi đậm ** hoặc __ nếu AI tự ý thêm vào
        line = line.replace('**', '').replace('__', '')
        
        # Bắt đa dạng: "1:", "1.", "1、", "[1]:", "Câu 1:"
        m = re.match(r'^(?:Câu\s*|\[)?(\d+)[\]:.、,-]+\s*(.*)', line, re.IGNORECASE)
        if m:
            idx = int(m.group(1)) - 1
            content = m.group(2).strip()
            if 0 <= idx < len(batch) and content:
                parsed[idx] = content
                matched_count += 1
                
    # NẾU AI LƯỜI KHÔNG ĐÁNH SỐ THỨ TỰ, nhưng số dòng trả về = đúng số dòng gửi đi
    if matched_count == 0 and len(lines) == len(batch):
        for idx, line in enumerate(lines):
            # Xóa các gạch đầu dòng vô nghĩa nếu có
            content = re.sub(r'^[-+*]\s*', '', line).strip()
            parsed[idx] = content
            
    return parsed


# ==========================================
# TU TIÊN GLOSSARY — THÊM MỚI
# ==========================================

_GLOSSARY_PRONOUNS = """XƯNG HÔ BẮT BUỘC (không được dùng từ khác):
- tôi/mình → "ta" | bạn/mày → "ngươi" | anh ấy/cậu ta → "hắn"
- cô ấy/cô ta → "nàng" | ông ấy → "lão giả" | bà ấy → "lão ẩu"
- chúng tôi → "chúng ta" | mọi người → "chư vị"
- chàng trai → "tiểu tử" | cô gái → "tiểu nha đầu"
- anh trai → "huynh trưởng" | em trai → "đệ đệ" | chị gái → "tỷ tỷ" | em gái → "muội muội"
- thầy giáo/thầy → "sư tôn" | học sinh → "đệ tử"
- đàn anh → "sư huynh" | đàn em → "sư đệ" | đồng nghiệp → "đồng môn\""""

_GLOSSARY_CULTIVATION = """THUẬT NGỮ TU TIÊN BẮT BUỘC:
- năng lượng/khí → "linh khí" | ma thuật/phép thuật → "pháp thuật/thần thông"
- kỹ năng/chiêu → "công pháp" | cấp độ/trình độ → "cảnh giới"
- kinh nghiệm → "tu vi" | sức mạnh → "thực lực" | tuổi thọ → "thọ nguyên"
- thuốc → "đan dược" | vũ khí → "pháp bảo" | tiền/vàng → "linh thạch"
- cơ thể → "nhục thân" | linh hồn → "thần hồn" | nhận thức → "thần thức"
- thiên tài → "thiên kiêu" | kẻ thất bại/vô dụng → "phế vật"
- sấm sét/thiên lôi → "lôi kiếp" | vượt kiếp → "độ kiếp"
- đột phá → "đột phá cảnh giới" | tu luyện → "tu luyện"
- trường sinh bất tử → "trường sinh bất diệt" | đầu thai → "đoạt xá"
- may mắn/cơ hội → "cơ duyên" | nguy hiểm → "hung hiểm\""""

_GLOSSARY_SECTS = """TỔ CHỨC / TÔNG MÔN:
- trường học → "tông môn" | lớp học → "nội môn"
- sếp/giám đốc → "tông chủ" | quản lý/giáo sư → "trưởng lão"
- vợ → "đạo lữ" | chồng → "phu quân" | vợ lẽ → "tiểu thiếp"
- thành phố → "thành trì" | quốc gia → "vương triều" | thế giới → "thiên hạ\""""

_GLOSSARY_REALMS = """CẢNH GIỚI (thấp → cao):
Luyện Khí → Trúc Cơ → Kim Đan → Nguyên Anh → Hóa Thần → Luyện Hư → Hợp Thể → Đại Thừa → Độ Kiếp → Thánh Cảnh
- "sửa đổi" → "tu luyện" | "cõi đúc móng" → "Trúc Cơ Cảnh" | "cõi kim dược" → "Kim Đan Cảnh\""""


class TuTienGlossary:
    def __init__(self, topic: str = "Tu Tiên / Kiếm Hiệp"):
        self.topic = topic
        self.cn_vn_dict = {} # Từ điển Tiếng Trung -> Tiếng Việt
        self._load()

    def _load(self):
        if os.path.exists("local_dictionary.json"):
            try:
                with open("local_dictionary.json", 'r', encoding='utf-8') as f:
                    self.cn_vn_dict = json.load(f).get(self.topic, {})
            except Exception:
                self.cn_vn_dict = {}

    def build_ai_prompt(self, source_text: str = "") -> str:
        """Gắn từ điển Trung -> Việt trực tiếp vào não AI"""
        parts = [
            "=== TỪ ĐIỂN THUẬT NGỮ BẮT BUỘC ===",
            "Khi dịch, TUYỆT ĐỐI phải giữ nguyên hoặc dịch các từ tiếng Trung sau sang tiếng Việt tương ứng:"
        ]
        
        # Chỉ nhét những từ có xuất hiện trong đoạn text hiện tại để AI đỡ bị ngợp
        detected = []
        for cn_word, vn_word in self.cn_vn_dict.items():
            if cn_word in source_text:
                detected.append(f"- {cn_word} -> {vn_word}")
        
        if detected:
            parts.append("\n".join(detected))
            return "\n".join(parts) + "\n\n"
        return ""

    def pre_process_google(self, cn_text: str):
        """Kỹ thuật Bọc Biến (Placeholder) siêu việt dành cho Google Dịch"""
        restore_map = {}
        counter = 1
        result = cn_text
        
        # Sắp xếp từ khóa tiếng Trung từ dài đến ngắn để không bị thay thế đè
        sorted_cn_keys = sorted(self.cn_vn_dict.keys(), key=len, reverse=True)
        for cn_word in sorted_cn_keys:
            if cn_word in result:
                ph = f" [P{counter:03d}] " # Thêm khoảng trắng để GG không dịch dính chữ
                restore_map[f"[P{counter:03d}]"] = self.cn_vn_dict[cn_word]
                result = result.replace(cn_word, ph)
                counter += 1
        return result, restore_map

    def post_process_google(self, vn_text: str, restore_map: dict) -> str:
        """Mở bọc Khôi phục tiếng Việt"""
        for ph, vn_word in restore_map.items():
            # Google có thể tự ý thêm khoảng trắng thành [ P001 ]
            pattern = re.compile(r'\[\s*' + ph[1:-1] + r'\s*\]', re.IGNORECASE)
            vn_text = pattern.sub(vn_word, vn_text)
        return vn_text
        
    def google_translate_batch(self, texts: list, translator) -> list:
        if not texts:
            return []
        DELIM = "\n||||\n"
        protected_list, rmap_list = [], []
        
        # 1. Bọc từ tiếng Trung thành biến thế thân
        for t in texts:
            p, rmap = self.pre_process_google(t)
            protected_list.append(p)
            rmap_list.append(rmap)
            
        try:
            joined = DELIM.join(protected_list)
            # 2. Gửi cho Google Dịch
            translated = translator.translate(joined)
            parts = translated.split(DELIM)
        except Exception:
            parts = []
            for pt in protected_list:
                try:
                    parts.append(translator.translate(pt))
                    time.sleep(0.05)
                except Exception:
                    parts.append(pt)
                    
        while len(parts) < len(texts):
            parts.append(texts[len(parts)])
            
        results = []
        for i, part in enumerate(parts[:len(texts)]):
            # 3. Mở bọc biến thế thân để nhét Tiếng Việt chuẩn vào
            restored = self.post_process_google(part.strip(), rmap_list[i])
            # Dọn dẹp khoảng trắng thừa do bọc biến gây ra
            restored = re.sub(r'\s+', ' ', restored).replace(' ,', ',').replace(' .', '.')
            results.append(restored)
            
        return results
    
    def apply(self, text: str) -> str:
        """Hậu xử lý: thay thế các từ Hán còn sót trong bản dịch."""
        if not self.cn_vn_dict:
            return text
        sorted_cn_keys = sorted(self.cn_vn_dict.keys(), key=len, reverse=True)
        for cn_word in sorted_cn_keys:
            if cn_word in text:
                text = text.replace(cn_word, self.cn_vn_dict[cn_word])
        return text


# ==========================================
# LUỒNG XỬ LÝ NGẦM
# ==========================================
class TranslationWorker(QThread):
    progress_update = pyqtSignal(int)
    status_update = pyqtSignal(str)
    finished_success = pyqtSignal(str)
    finished_error = pyqtSignal(str)

    def __init__(self, file_path, save_path, api_keys,
                 topic, batch_size, enable_audio, voice_model, trans_mode):
        super().__init__()
        self.file_path   = file_path
        self.save_path   = save_path
        self.api_keys    = api_keys if isinstance(api_keys, list) else [api_keys]
        self.api_key     = self.api_keys[0]
        self.current_key_idx = 0
        self.topic       = topic
        self.batch_size  = batch_size
        self.enable_audio  = enable_audio
        self.voice_model   = voice_model
        self.translation_mode = trans_mode
        self.is_paused   = False
        self.gemini_dead = False
        self.done_count  = 0
        self.workspace_dir  = self.save_path + "_workspace"
        self.durations_file = os.path.join(self.workspace_dir, "durations.json")
        self.durations   = {}
        self._recent_translated = []
        self.glossary    = None
        self._gemini_model      = None
        self._gemini_model_name = None

    def toggle_pause(self):
        self.is_paused = not self.is_paused
        return self.is_paused

    def set_translation_mode(self, mode):
        self.translation_mode = mode
        if mode == "AI":
            self.gemini_dead = False

    def _rotate_key(self, remove_current=False):
        """
        Chuyển sang Gemini key tiếp theo xoay vòng.
        Nếu remove_current=True, xóa hẳn key đó khỏi danh sách (do hết Quota ngày).
        """
        if remove_current and len(self.api_keys) > 0:
            self.api_keys.pop(self.current_key_idx)
        else:
            self.current_key_idx += 1

        if len(self.api_keys) == 0:
            self.gemini_dead = True
            if self.translation_mode == "AI":
                self.translation_mode = "OLLAMA"
                self.status_update.emit("💀 Tất cả Key đã chết! → Chuyển sang Ollama/GG...")
            return False

        self.current_key_idx = self.current_key_idx % len(self.api_keys)
        self.api_key = self.api_keys[self.current_key_idx]
        
        self.status_update.emit(f"🔄 Chuyển sang Key {self.current_key_idx + 1}/{len(self.api_keys)}...")
        try:
            genai.configure(api_key=self.api_key)
            self._gemini_model = genai.GenerativeModel(self._gemini_model_name)
            return True
        except Exception:
            return self._rotate_key(remove_current=True)

    # --------------------------------------------------
    # XÂY DỰNG STYLE PROMPT
    # --------------------------------------------------
    def _get_style(self):
        if self.topic == "Tu Tiên / Kiếm Hiệp":
            return (
                "Bối cảnh: Thuyết minh / Review truyện tranh (Manhwa) thể loại Tu Tiên, Hệ Thống, Trọng Sinh trên TikTok. "
                "YÊU CẦU TỐI THƯỢNG: Phải dùng văn phong HÁN VIỆT (Tiên hiệp) cực kỳ ngạo nghễ, bá đạo, súc tích. TUYỆT ĐỐI KHÔNG dịch kiểu hiện đại thô kệch. "
                "BÍ KÍP CHUYỂN NGỮ BẮT BUỘC: "
                "- 'bắt đầu' -> 'khai cục' (VD: Khai cục vô địch, khai cục đánh dấu). "
                "- 'người đàn ông/thanh niên' -> 'nam nhân/thanh niên'. "
                "- 'cô gái/nữ hoàng' -> 'nữ tử/Nữ Đế/Thánh Nữ'. "
                "- 'xe ngựa' -> 'loan giá / chiến xa / long liễn'. "
                "- 'nhận đồ đệ' -> 'thu đồ đệ'. "
                "- 'giết/chết' -> 'trảm sát/vẫn lạc/ngã xuống'. "
                "- 'hệ thống' -> giữ nguyên là 'Hệ thống'. "
                "Xưng hô: Ta - Ngươi, Bản tôn, Lão phu, Sư tôn, Đồ nhi. "
                "Câu văn cần có nhịp điệu mạnh mẽ, giật gân, cuốn hút người nghe."
            )
        elif self.topic == "Đô thị Tu Tiên":
            return (
                "Bối cảnh: Tiên Đế/Đại năng hùng mạnh tái sinh vào thời hiện đại. "
                "TUYỆT ĐỐI không dịch Tiên Đế thành 'cô gái' hay 'ông già'. "
                "Nhân vật chính xưng 'Bản tôn' hoặc 'Ta', gọi kẻ khác là 'Ngươi', 'Phế vật', 'Sâu kiến'. "
                "Giọng văn ngạo mạn, bá đạo, tàn nhẫn. Ghép nối câu đứt đoạn cho liền mạch."
            )
        elif self.topic == "Phim Hài / Lầy Lội":
            return "Văn phong hài hước, lầy lội, Gen Z, từ lóng TikTok. Dịch thoát ý để gây cười, xéo sắc nhưng duyên dáng."
        elif self.topic == "Review / Bán Hàng":
            return "Văn phong mời chào, năng động. Nhấn mạnh ưu điểm sản phẩm. Xưng hô: Mình - Các bạn, Shop - Khách yêu."
        elif self.topic == "Kinh Dị / Giật Gân":
            return "Văn phong u ám, đáng sợ, kịch tính, hồi hộp. Tập trung vào cảm giác rùng rợn."
        else:
            return "Dịch sát nghĩa, văn phong tự nhiên, lịch sự, dễ hiểu."

    # --------------------------------------------------
    # LÀM NGỮ CẢNH TỪ CÁC CÂU ĐÃ DỊCH TRƯỚC
    # --------------------------------------------------
    def _get_context_block(self):
        if not self._recent_translated:
            return ""
        lines = "\n".join(f"- {t}" for t in self._recent_translated[-6:])
        return f"\n[NGỮ CẢNH 6 câu vừa dịch - dùng để duy trì mạch truyện, KHÔNG dịch lại]:\n{lines}\n"

    # --------------------------------------------------
    # DỊCH BẰNG OLLAMA
    # --------------------------------------------------
    def _translate_ollama(self, text_to_translate, batch, style, current_topic_dict, sorted_dict_keys):
        context_block = self._get_context_block()

        glossary_block = ""
        if self.glossary:
            glossary_block = self.glossary.build_ai_prompt(text_to_translate) + "\n\n"

        system_prompt = (
            f"{glossary_block}"
            f"Bạn là dịch giả phụ đề phim chuyên nghiệp từ tiếng Trung sang tiếng Việt.\n"
            f"PHONG CÁCH BẮT BUỘC: {style}\n\n"
            f"QUY TẮC SỐNG CÒN:\n"
            f"1. DỊCH 100% SANG TIẾNG VIỆT. TUYỆT ĐỐI KHÔNG GIỮ LẠI BẤT KỲ CHỮ HÁN/TIẾNG TRUNG NÀO trong bản dịch.\n"
            f"2. Giữ nguyên định dạng số thứ tự nghiêm ngặt: \"1: bản dịch\", \"2: bản dịch\", ... KHÔNG tự ý thay đổi ký tự phân tách.\n"
            f"3. Dịch TOÀN BỘ {len([l for l in text_to_translate.split(chr(10)) if l.strip()])} câu, KHÔNG bỏ sót câu, KHÔNG tự ý gộp câu.\n"
            f"4. Xưng hô nhất quán, câu văn nối tiếp mạch lạc. TUYỆT ĐỐI KHÔNG lặp từ hoặc lặp cụm từ trong cùng một câu.\n"
            f"5. NGHIÊM CẤM bọc văn bản trong thẻ code block markdown (```), KHÔNG sử dụng ký tự bôi đậm (**).\n"
            f"6. Không giải thích, không xin chào — CHỈ TRẢ VỀ BẢN DỊCH TIẾNG VIỆT ĐÚNG KHUÔN MẪU."
        )

        user_msg = f"{context_block}\nDanh sách cần dịch:\n{text_to_translate}"

        url = "http://localhost:11434/api/chat"
        payload = {
            "model": "qwen2.5:7b",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_msg}
            ],
            "stream": False,
            "keep_alive": -1,
            "options": {
                "num_ctx": 4096,
                "temperature": 0.3,
                "repeat_penalty": 1.05,
                "top_p": 0.9,
                "top_k": 40
            }
        }

        attempt = 0
        while attempt < 3:
            while self.is_paused:
                time.sleep(0.5)
            if self.translation_mode != "OLLAMA":
                return False, []

            try:
                self.status_update.emit(f"🤖 Ollama đang dịch... (Lần {attempt+1}/3)")
                response = requests.post(url, json=payload, timeout=180)

                if response.status_code != 200:
                    raise Exception(f"HTTP {response.status_code}: {response.text[:200]}")

                result_text = response.json().get("message", {}).get("content", "").strip()
                if not result_text:
                    raise Exception("Ollama trả về rỗng")

                parsed = parse_translated_lines(result_text, batch)

                untranslated_indices = []
                for j, sub in enumerate(batch):
                    if not has_chinese(sub.text) and is_vietnamese(sub.text):
                        continue

                    if j in parsed and parsed[j]:
                        if self.glossary:
                            translated = self.glossary.apply(parsed[j])
                        else:
                            translated = apply_dictionary(parsed[j], current_topic_dict, sorted_dict_keys)
                        
                        if has_chinese(translated):
                            untranslated_indices.append(j)
                        else:
                            batch[j].text = translated
                            self._recent_translated.append(translated)
                    else:
                        if has_chinese(sub.text) or not is_vietnamese(sub.text):
                            untranslated_indices.append(j)

                if len(self._recent_translated) > 20:
                    self._recent_translated = self._recent_translated[-20:]

                return True, untranslated_indices

            except requests.exceptions.ConnectionError:
                self.status_update.emit("❌ Không kết nối được Ollama! Hãy chắc chắn Ollama đang chạy (ollama serve).")
                time.sleep(3)
                attempt += 1
            except Exception as e:
                self.status_update.emit(f"⚠️ Ollama lỗi: {str(e)[:80]}. Thử lại...")
                time.sleep(2)
                attempt += 1

        return False, list(range(len(batch)))

    # --------------------------------------------------
    # FALLBACK: DỊCH CÁC CÂU SÓT BẰNG GOOGLE
    # --------------------------------------------------
    def _fallback_google_lines(self, batch, indices, fallback_translator, current_topic_dict, sorted_dict_keys):
        if not indices:
            return

        texts = [batch[j].text.strip() for j in indices]

        if self.glossary:
            translated_list = self.glossary.google_translate_batch(texts, fallback_translator)
            while len(translated_list) < len(indices):
                translated_list.append(texts[len(translated_list)])
            for k, j in enumerate(indices):
                batch[j].text = translated_list[k]
                self._recent_translated.append(translated_list[k])
            if len(self._recent_translated) > 20:
                self._recent_translated = self._recent_translated[-20:]
            return

        try:
            block = "\n||||\n".join(texts)
            translated_block = fallback_translator.translate(block)
            translated_parts = translated_block.split("\n||||\n")

            for k, j in enumerate(indices):
                if k < len(translated_parts):
                    t_text = translated_parts[k].strip()
                else:
                    t_text = texts[k]
                t_text = apply_dictionary(t_text, current_topic_dict, sorted_dict_keys)
                batch[j].text = t_text
                self._recent_translated.append(t_text)

        except Exception:
            for j in indices:
                try:
                    t_text = fallback_translator.translate(batch[j].text.strip())
                    t_text = apply_dictionary(t_text, current_topic_dict, sorted_dict_keys)
                    batch[j].text = t_text
                    self._recent_translated.append(t_text)
                    time.sleep(0.5)
                except Exception:
                    pass

    # --------------------------------------------------
    # TẠO AUDIO
    # --------------------------------------------------
    def _update_progress(self, total_lines):
        self.done_count += 1
        if self.done_count % 10 == 0 or self.done_count == total_lines:
            progress = 50 + int((self.done_count / total_lines) * 45)
            self.progress_update.emit(progress)
            self.status_update.emit(f"Đang đúc Audio: {self.done_count}/{total_lines} câu")

    async def get_sync_voice_async(self, job, semaphore, total_lines):
        idx = job['idx']
        text = job['text']
        target_dur = job['target_dur']
        chunk_path = os.path.join(self.workspace_dir, f"seg_{idx:05d}.wav")

        if os.path.exists(chunk_path):
            try:
                check_audio = AudioSegment.from_file(chunk_path)
                if len(check_audio) >= 50:
                    self.durations[str(idx)] = len(check_audio)
                    self._update_progress(total_lines)
                    return True
                else:
                    os.remove(chunk_path)
            except:
                if os.path.exists(chunk_path):
                    os.remove(chunk_path)

        async with semaphore:
            await asyncio.sleep(0.1)
            clean_text = re.sub(
                r"[^\w\s\.,!?áàảãạăắằẳẵặâấầẩẫậéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđĐ]",
                "", text
            ).strip()

            if not clean_text:
                AudioSegment.silent(duration=target_dur, frame_rate=24000).export(chunk_path, format="wav")
                self.durations[str(idx)] = target_dur
                self._update_progress(total_lines)
                return True

            attempt = 0
            while attempt < 100:
                while self.is_paused:
                    await asyncio.sleep(0.5)
                attempt += 1
                temp_raw = f"temp_{uuid.uuid4().hex}.mp3"
                try:
                    communicate = edge_tts.Communicate(clean_text, self.voice_model, rate="+15%")
                    await asyncio.wait_for(communicate.save(temp_raw), timeout=15.0)
                    if not os.path.exists(temp_raw) or os.path.getsize(temp_raw) == 0:
                        raise Exception("Mạng rỗng")

                    audio = AudioSegment.from_file(temp_raw)
                    current_ms = len(audio)
                    if current_ms < 50:
                        raise Exception("Quá ngắn")

                    if current_ms > target_dur:
                        ratio = current_ms / target_dur
                        needed_rate = int((ratio * 1.15 - 1) * 100) + 2
                        needed_rate = min(needed_rate, 150)
                        fast_comm = edge_tts.Communicate(clean_text, self.voice_model, rate=f"+{needed_rate}%")
                        await asyncio.wait_for(fast_comm.save(temp_raw), timeout=15.0)
                        audio = AudioSegment.from_file(temp_raw)
                        current_ms = len(audio)

                    if current_ms > target_dur:
                        audio = audio[:target_dur]
                        if target_dur > 50:
                            audio = audio.fade_out(50)

                    audio = audio + 3
                    audio = audio.set_frame_rate(24000).set_channels(1)
                    audio.export(chunk_path, format="wav")
                    self.durations[str(idx)] = len(audio)
                    if os.path.exists(temp_raw):
                        os.remove(temp_raw)
                    self._update_progress(total_lines)
                    return True

                except Exception:
                    if os.path.exists(temp_raw):
                        os.remove(temp_raw)
                    if attempt < 3:
                        await asyncio.sleep(2)
                    elif attempt < 15:
                        await asyncio.sleep(5)
                    else:
                        await asyncio.sleep(15)

            AudioSegment.silent(duration=target_dur, frame_rate=24000).export(chunk_path, format="wav")
            self.durations[str(idx)] = target_dur
            self._update_progress(total_lines)
            return True

    # --------------------------------------------------
    # LUỒNG CHÍNH
    # --------------------------------------------------
    def run(self):
        try:
            local_dict = {}
            if os.path.exists("local_dictionary.json"):
                try:
                    with open("local_dictionary.json", 'r', encoding='utf-8') as f:
                        local_dict = json.load(f)
                except:
                    pass

            current_topic_dict = local_dict.get(self.topic, {})
            sorted_dict_keys = sorted(current_topic_dict.keys(), key=len, reverse=True)

            self.glossary = TuTienGlossary(topic=self.topic)
            self.status_update.emit(
                f"📖 Từ điển: {len(self.glossary.cn_vn_dict)} từ"
            )

            style = self._get_style()

            genai.configure(api_key=self.api_key)
            self.status_update.emit(
                f"Đang kết nối AI... (Dùng Key 1/{len(self.api_keys)})"
            )
            try:
                available_models = [
                    m.name for m in genai.list_models()
                    if 'generateContent' in m.supported_generation_methods
                ]
                target_model = next(
                    (p for p in ["models/gemini-1.5-flash", "models/gemini-1.5-pro", "models/gemini-pro"]
                     if p in available_models),
                    available_models[0] if available_models else "gemini-1.5-flash"
                )
            except Exception:
                target_model = "gemini-1.5-flash"

            self._gemini_model_name = target_model
            model = genai.GenerativeModel(target_model)
            self._gemini_model = model

            if self.file_path.lower().endswith(('.mp4', '.mkv', '.avi', '.mov')):
                self.status_update.emit("Đang nạp AI Whisper (Lần đầu có thể mất 1-3 phút)...")
                try:
                    whisper_model = WhisperModel("base", device="cpu", compute_type="int8")
                    self.status_update.emit("Đang nghe và chép chính tả Video...")
                    segments, info = whisper_model.transcribe(self.file_path, beam_size=5)
                    total_duration = info.duration

                    def format_time(seconds):
                        h, rem = divmod(seconds, 3600)
                        m, s = divmod(rem, 60)
                        ms = round((s - math.floor(s)) * 1000)
                        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{ms:03d}"

                    temp_srt = "temp_whisper.srt"
                    with open(temp_srt, "w", encoding="utf-8") as f:
                        for idx, segment in enumerate(segments, start=1):
                            while self.is_paused:
                                time.sleep(0.5)
                            if total_duration > 0:
                                prog = int((segment.end / total_duration) * 100)
                                self.progress_update.emit(prog)
                                self.status_update.emit(f"Đang nghe video: {prog}% ({int(segment.end)}/{int(total_duration)}s)")
                            f.write(f"{idx}\n{format_time(segment.start)} --> {format_time(segment.end)}\n{segment.text.strip()}\n\n")

                    self.file_path = temp_srt
                    self.progress_update.emit(0)
                    self.status_update.emit("Nghe xong! Bắt đầu dịch...")
                except Exception as e:
                    raise Exception(f"Lỗi Whisper: {str(e)}")

            if os.path.exists(self.save_path):
                subs = pysrt.open(self.save_path, encoding='utf-8')
                self.status_update.emit("Phát hiện tiến trình cũ, đang khôi phục...")
            elif os.path.exists(self.file_path):
                subs = pysrt.open(self.file_path, encoding='utf-8')
            else:
                raise Exception("File không tồn tại")

            sorted_items = sorted(list(subs), key=lambda x: x.start.ordinal)
            for i, item in enumerate(sorted_items):
                item.index = i + 1
            subs = pysrt.SubRipFile(items=sorted_items)
            total_lines = len(subs)

            fallback_translator = GoogleTranslator(source='zh-CN', target='vi')
            self.consecutive_failures = 0

            for i in range(0, total_lines, self.batch_size):
                while self.is_paused:
                    time.sleep(0.5)

                batch = list(subs[i: i + self.batch_size])

                lines_to_translate = []
                for j, sub in enumerate(batch):
                    if has_chinese(sub.text) or not is_vietnamese(sub.text):
                        lines_to_translate.append(f"{j+1}: {sub.text.strip()}")

                if not lines_to_translate:
                    progress_val = int(((i + len(batch)) / total_lines) * 50)
                    self.progress_update.emit(progress_val)
                    self.status_update.emit(f"Đã dịch: {min(i + self.batch_size, total_lines)}/{total_lines} câu")
                    continue

                text_to_translate = "\n".join(lines_to_translate)
                batch_success = False
                untranslated_after_ai = []

                if self.translation_mode == "OLLAMA":
                    batch_success, untranslated_after_ai = self._translate_ollama(
                        text_to_translate, batch, style, current_topic_dict, sorted_dict_keys
                    )

                    if untranslated_after_ai:
                        self.status_update.emit(
                            f"🔄 Google dịch bù {len(untranslated_after_ai)} câu Ollama bỏ sót..."
                        )
                        self._fallback_google_lines(
                            batch, untranslated_after_ai,
                            fallback_translator, current_topic_dict, sorted_dict_keys
                        )
                        time.sleep(1)

                elif self.translation_mode == "AI" and not self.gemini_dead:
                    glossary_block = ""
                    if self.glossary:
                        glossary_block = self.glossary.build_ai_prompt(text_to_translate) + "\n\n"

                    prompt = (
                        f"{glossary_block}"
                        f"Nhiệm vụ: Dịch TOÀN BỘ danh sách sau sang TIẾNG VIỆT.\n"
                        f"Phong cách: {style}\n"
                        f"{self._get_context_block()}"
                        f"YÊU CẦU:\n"
                        f"1. Giữ nguyên định dạng số thứ tự 1:, 2:...\n"
                        f"2. KHÔNG lặp từ, KHÔNG lặp cụm từ trong cùng câu.\n"
                        f"3. Câu sau liên kết mạch lạc với câu trước.\n"
                        f"4. Chỉ trả về bản dịch, tuyệt đối không giải thích.\n"
                        f"\nDanh sách:\n{text_to_translate}"
                    )

                    # Delay giữa các batch để tránh 429
                    if i > 0:
                        self.status_update.emit("⏳ Nghỉ 4s giữa batch (tránh rate-limit)...")
                        time.sleep(4)

                    attempt = 0
                    # ✅ FIX #1: Biến đếm số lần xoay key — tránh loop vô tận khi all-key rate-limit
                    key_rotations = 0
                    MAX_KEY_ROTATIONS = len(self.api_keys)

                    while attempt < 5:
                        if self.translation_mode != "AI":
                            break

                        while self.is_paused:
                            time.sleep(0.5)

                        try:
                            self.status_update.emit(
                                f"🤖 Gemini đang dịch batch {i//self.batch_size + 1} "
                                f"(Key {self.current_key_idx + 1}/{len(self.api_keys)}, Lần {attempt+1}/5)..."
                            )
                            response = model.generate_content(prompt)
                            try:
                                result_text = response.text
                            except ValueError:
                                raise Exception("Safety Block")

                            # Xử lý result_text rỗng — không để vòng lặp bất tử
                            if not result_text or not result_text.strip():
                                self.status_update.emit("⚠️ API trả về rỗng, thử lại...")
                                attempt += 1
                                time.sleep(2)
                                continue

                            parsed = parse_translated_lines(result_text, batch)
                            for j, sub in enumerate(batch):
                                if j in parsed and parsed[j]:
                                    if self.glossary:
                                        translated = self.glossary.apply(parsed[j])
                                    else:
                                        translated = apply_dictionary(
                                            parsed[j], current_topic_dict, sorted_dict_keys
                                        )
                                    batch[j].text = translated
                                    self._recent_translated.append(translated)

                            untranslated_after_ai = [
                                j for j, sub in enumerate(batch)
                                if has_chinese(sub.text) or not is_vietnamese(sub.text)
                            ]

                            if len(self._recent_translated) > 20:
                                self._recent_translated = self._recent_translated[-20:]

                            batch_success = True
                            self.consecutive_failures = 0
                            self.status_update.emit(f"✅ Gemini dịch xong batch, còn {len(untranslated_after_ai)} câu sót.")
                            break

                        except Exception as e:
                            err_msg = str(e).lower()
                            self.status_update.emit(f"[DEBUG] Lỗi Gemini: {str(e)[:80]}")

                            # 1. Nội dung nhạy cảm → bỏ batch này, nhường Google
                            if "safety" in err_msg or "blocked" in err_msg:
                                self.status_update.emit("⚠️ Nội dung nhạy cảm → nhường Google dịch batch này.")
                                self.consecutive_failures = 0
                                break

                            # ✅ FIX #2: Thu hẹp điều kiện xóa key — tránh xóa nhầm do "model not found"
                            elif any(k in err_msg for k in [
                                "exhausted", "quota", "billing",
                                "invalid api key", "api key not valid",
                                "403", "unauthenticated", "permission denied"
                            ]):
                                self.status_update.emit(f"❌ Key {self.current_key_idx+1} hỏng → Xóa & đổi key...")
                                rotated = self._rotate_key(remove_current=True)
                                if rotated:
                                    model = self._gemini_model
                                    attempt = 0
                                    key_rotations = 0  # reset vì đây là key mới hoàn toàn
                                    time.sleep(1)
                                    continue
                                else:
                                    break

                            # 3. Rate-limit (429) hoặc server quá tải → Chờ rồi thử lại
                            elif "429" in err_msg or "rate" in err_msg or "overloaded" in err_msg or "503" in err_msg:
                                wait_time = 10 if attempt < 2 else 20
                                self.status_update.emit(
                                    f"⏳ Rate-limit! Chờ {wait_time}s "
                                    f"(Lần {attempt+1}/5, Key {self.current_key_idx+1}/{len(self.api_keys)})..."
                                )
                                time.sleep(wait_time)
                                attempt += 1

                                # Xoay key nhưng có giới hạn — tránh loop vô tận
                                if attempt >= 2 and len(self.api_keys) > 1 and key_rotations < MAX_KEY_ROTATIONS:
                                    rotated = self._rotate_key(remove_current=False)
                                    if rotated:
                                        model = self._gemini_model
                                        attempt = 0
                                        key_rotations += 1  # đếm số lần xoay
                                        self.status_update.emit(
                                            f"🔄 Đổi sang Key {self.current_key_idx+1} "
                                            f"(đã xoay {key_rotations}/{MAX_KEY_ROTATIONS} lần)..."
                                        )
                                elif key_rotations >= MAX_KEY_ROTATIONS:
                                    # Đã xoay hết vòng tất cả key mà vẫn bị rate-limit
                                    # Không reset attempt nữa → vòng lặp sẽ thoát tự nhiên
                                    self.status_update.emit(
                                        "⚠️ Tất cả key đều bị rate-limit! Chờ thêm 30s rồi tiếp tục..."
                                    )
                                    time.sleep(30)
                                continue

                            # 4. Lỗi mạng / không xác định → thử lại
                            else:
                                self.status_update.emit(f"⚠️ Lỗi không xác định: {str(e)[:60]}. Thử lại ({attempt+1}/5)...")
                                time.sleep(5)
                                attempt += 1

                    if not batch_success and not self.gemini_dead and self.translation_mode == "AI":
                        self.consecutive_failures += 1
                        self.status_update.emit(
                            f"⚠️ Batch thất bại ({self.consecutive_failures}/5 lần liên tiếp)..."
                        )
                        if self.consecutive_failures >= 5:
                            self.gemini_dead = True
                            self.status_update.emit("💀 Lỗi API 5 lần liên tiếp → Chuyển sang chế độ dự phòng!")

                use_google_fallback = (
                    self.translation_mode == "GG"
                    or self.gemini_dead
                )

                if use_google_fallback:
                    untranslated_indices = [
                        j for j, sub in enumerate(batch)
                        if has_chinese(sub.text) or not is_vietnamese(sub.text)
                    ]
                    if untranslated_indices:
                        self.status_update.emit(f"📡 Google dịch {len(untranslated_indices)} câu...")
                        self._fallback_google_lines(
                            batch, untranslated_indices,
                            fallback_translator, current_topic_dict, sorted_dict_keys
                        )
                        time.sleep(1)
                elif untranslated_after_ai:
                    self.status_update.emit(f"🔄 Google dịch bù {len(untranslated_after_ai)} câu sót...")
                    self._fallback_google_lines(
                        batch, untranslated_after_ai,
                        fallback_translator, current_topic_dict, sorted_dict_keys
                    )
                    time.sleep(1)

                progress_val = int(((i + len(batch)) / total_lines) * 50)
                self.progress_update.emit(progress_val)
                self.status_update.emit(f"Đã dịch: {min(i + self.batch_size, total_lines)}/{total_lines} câu")

                try:
                    subs.save(self.save_path, encoding='utf-8')
                except:
                    pass

                gc.collect()

            if self.enable_audio and total_lines > 0:
                self.status_update.emit("Khởi tạo tiến trình đúc Audio Workspace...")
                os.makedirs(self.workspace_dir, exist_ok=True)

                if os.path.exists(self.durations_file):
                    try:
                        with open(self.durations_file, 'r') as f:
                            self.durations = json.load(f)
                    except:
                        pass

                try:
                    loop = asyncio.get_event_loop()
                except:
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)

                BATCH_AUDIO = 50
                self.done_count = 0
                semaphore = asyncio.Semaphore(15)

                for i in range(0, total_lines, BATCH_AUDIO):
                    while self.is_paused:
                        time.sleep(0.5)
                    batch = subs[i:i + BATCH_AUDIO]
                    tasks = []
                    for j, sub in enumerate(batch):
                        global_idx = i + j
                        target_dur = max(100, sub.end.ordinal - sub.start.ordinal)
                        tasks.append(self.get_sync_voice_async(
                            {'idx': global_idx, 'text': sub.text, 'target_dur': target_dur},
                            semaphore, total_lines
                        ))
                    loop.run_until_complete(asyncio.gather(*tasks))
                    with open(self.durations_file, 'w') as f:
                        json.dump(self.durations, f)
                    gc.collect()

                loop.close()

                while self.is_paused:
                    time.sleep(0.5)
                self.status_update.emit("Đang ghép audio bằng FFmpeg...")

                concat_lines = []
                current_time_ms = 0
                first_start = subs[0].start.ordinal if total_lines > 0 else 0
                if first_start > 0:
                    intro_path = os.path.join(self.workspace_dir, "intro_gap.wav")
                    if not os.path.exists(intro_path):
                        AudioSegment.silent(duration=first_start, frame_rate=24000).export(intro_path, format="wav")
                    concat_lines.append(f"file '{os.path.basename(intro_path)}'")
                    current_time_ms += first_start

                for i, sub in enumerate(subs):
                    start_ms = sub.start.ordinal
                    gap_ms = start_ms - current_time_ms
                    if gap_ms > 0:
                        gap_path = os.path.join(self.workspace_dir, f"gap_{i:05d}.wav")
                        if not os.path.exists(gap_path):
                            AudioSegment.silent(duration=gap_ms, frame_rate=24000).export(gap_path, format="wav")
                        concat_lines.append(f"file '{os.path.basename(gap_path)}'")
                        current_time_ms += gap_ms

                    chunk_path = os.path.join(self.workspace_dir, f"seg_{i:05d}.wav")
                    if os.path.exists(chunk_path):
                        concat_lines.append(f"file '{os.path.basename(chunk_path)}'")
                        current_time_ms += self.durations.get(str(i), 50)
                    else:
                        dummy_path = os.path.join(self.workspace_dir, f"dummy_{i:05d}.wav")
                        if not os.path.exists(dummy_path):
                            AudioSegment.silent(duration=50, frame_rate=24000).export(dummy_path, format="wav")
                        concat_lines.append(f"file '{os.path.basename(dummy_path)}'")
                        current_time_ms += 50

                concat_list_path = os.path.join(self.workspace_dir, "concat.txt")
                with open(concat_list_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(concat_lines))

                final_audio_path = self.save_path.replace(".srt", "_FULL_VOICE.mp3")
                subprocess.run(
                    ["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                     "-i", concat_list_path, "-c:a", "libmp3lame", "-b:a", "128k", final_audio_path],
                    cwd=self.workspace_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )

                self.status_update.emit("✅ Hoàn tất! Bấm Dọn Dẹp nếu nghe khớp 100%.")
                self.progress_update.emit(100)

            subs.save(self.save_path, encoding='utf-8')
            self.finished_success.emit(self.save_path)

        except Exception as e:
            self.finished_error.emit(str(e))


# ==========================================
# [MỚI] LUỒNG ĐỒNG BỘ AUDIO CAPCUT TTS
# ==========================================
class CapCutAudioSyncWorker(QThread):
    progress_update  = pyqtSignal(int)
    status_update    = pyqtSignal(str)
    finished_success = pyqtSignal(str)
    finished_error   = pyqtSignal(str)

    def __init__(self, json_path: str, output_path: str):
        super().__init__()
        self.json_path   = json_path
        self.output_path = output_path

    def _resolve_path(self, raw: str, project_dir: str) -> str | None:
        if not raw: return None
        raw = raw.replace("file:///", "").replace("file://", "")
        
        import re
        clean_rel_path = re.sub(r'##_draftpath_placeholder_[a-zA-Z0-9\-]+_##[/\\]?', '', raw)
        clean_rel_path = clean_rel_path.replace('/', os.sep).replace('\\', os.sep)
        
        basename = os.path.basename(clean_rel_path)
        capcut_user_data = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'CapCut', 'User Data')
        
        candidates = [
            os.path.join(project_dir, clean_rel_path),
            os.path.join(project_dir, 'textReading', basename),
            clean_rel_path,
            os.path.join(project_dir, basename),
            os.path.join(capcut_user_data, 'Cache', 'audio', basename),
            os.path.join(capcut_user_data, 'Cache', 'TTS', basename),
        ]
        for c in candidates:
            if os.path.isfile(c): return c
        return None

    def _parse_capcut_json(self, data: dict, project_dir: str) -> list:
        audio_materials: dict[str, str] = {}
        materials = data.get("materials", {})
        
        for cat in ["audios", "audio_effects", "sound_channel", "tts"]:
            items = materials.get(cat, [])
            for item in items:
                mat_id = item.get("id")
                raw_path = item.get("path")
                if mat_id and raw_path:
                    resolved = self._resolve_path(raw_path, project_dir)
                    if resolved and any(ext in resolved.lower() for ext in ['.mp3', '.wav', '.m4a', '.aac', '.flac']):
                        audio_materials[mat_id] = resolved

        segments = []
        for t_idx, track in enumerate(data.get("tracks", [])):
            for s_idx, seg in enumerate(track.get("segments", [])):
                mat_ids = []
                if seg.get("material_id"): mat_ids.append(seg.get("material_id"))
                if isinstance(seg.get("extra_material_refs"), list): 
                    mat_ids.extend(seg.get("extra_material_refs"))

                filepath = None
                for mid in mat_ids:
                    if mid in audio_materials:
                        filepath = audio_materials[mid]
                        break

                if filepath:
                    t_range = seg.get("target_timerange", {})
                    s_range = seg.get("source_timerange",  {})
                    
                    start_ms    = t_range.get("start",    0) // 1000
                    duration_ms = t_range.get("duration", 0) // 1000
                    src_start   = s_range.get("start",    0) // 1000
                    src_dur     = s_range.get("duration", duration_ms) // 1000

                    if duration_ms > 0:
                        segments.append({
                            "path":         filepath,
                            "start_ms":     start_ms,
                            "src_start_ms": src_start,
                            "src_dur_ms":   src_dur,
                        })

        segments.sort(key=lambda x: x["start_ms"])
        return segments

    def run(self):
        try:
            from pydub.effects import speedup

            project_dir = os.path.dirname(self.json_path)
            
            self.status_update.emit("📖 Đang đọc project CapCut...")
            with open(self.json_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.status_update.emit("🔍 Đang quét audio TTS...")
            segments = self._parse_capcut_json(data, project_dir)

            if not segments:
                raise Exception("Lỗi: Không tìm thấy Audio thực tế trên ổ cứng!")

            total = len(segments)
            self.status_update.emit(f"🎵 Tìm thấy {total} đoạn. Đang dựng timeline...")

            last       = segments[-1]
            total_ms   = last["start_ms"] + last["src_dur_ms"] + 2000
            timeline = AudioSegment.silent(duration=total_ms, frame_rate=44100)

            skipped = 0
            for i, seg in enumerate(segments):
                try:
                    raw_audio = AudioSegment.from_file(seg["path"])
                    raw_audio = raw_audio.set_frame_rate(44100).set_channels(2)

                    src_s = seg["src_start_ms"]
                    src_e = src_s + seg["src_dur_ms"]
                    src_e = min(src_e, len(raw_audio))
                    chunk = raw_audio[src_s:src_e]

                    if len(chunk) < 10:
                        skipped += 1
                        continue

                    chunk = chunk + 1
                    pos = seg["start_ms"]
                    
                    if i < total - 1:
                        next_pos = segments[i+1]["start_ms"]
                        max_space = next_pos - pos
                        
                        if max_space > 50 and len(chunk) > max_space + 100:
                            ratio = len(chunk) / float(max_space)
                            try:
                                chunk = speedup(chunk, playback_speed=ratio, chunk_size=50, crossfade=25)
                            except Exception:
                                pass
                            if len(chunk) > max_space + 100:
                                chunk = chunk[:max_space + 100].fade_out(50)

                    if pos >= 0 and pos + len(chunk) <= total_ms:
                        timeline = timeline.overlay(chunk, position=pos)
                    elif pos >= 0:
                        allowed = total_ms - pos
                        if allowed > 10:
                            timeline = timeline.overlay(chunk[:allowed], position=pos)

                except Exception as ex:
                    skipped += 1
                    self.status_update.emit(f"⚠️ Bỏ qua đoạn {i+1}/{total}")
                    continue

                self.progress_update.emit(int((i + 1) / total * 90))
                self.status_update.emit(f"🔊 Đang ghép: {i+1}/{total} đoạn...")

            self.status_update.emit("💾 Đang xuất file MP3...")
            timeline.export(self.output_path, format="mp3", bitrate="128k")
            self.progress_update.emit(100)

            self.finished_success.emit(self.output_path)

        except Exception as e:
            logging.error(f"CapCutAudioSyncWorker error: {e}", exc_info=True)
            self.finished_error.emit(str(e))

# ==========================================
# GUI (GIAO DIỆN CHÍNH)
# ==========================================
class SubtitleApp(QWidget):
    def __init__(self):
        super().__init__()
        self.file_path = ""
        self.current_save_path = ""
        self.settings = QSettings("AI_Tools", "SubtitlePro")
        self.sync_json_path = ""
        self.initUI()

    def initUI(self):
        self.setWindowTitle('Auto Subtitle AI Pro - Bản Quyền @vuakhi27')
        self.setFixedSize(650, 750)
        self.setStyleSheet("""
            QWidget { background-color: #f4f5f7; color: #2c3e50; }
            QLineEdit, QComboBox { background-color: white; color: black; padding: 10px; border: 1px solid #ddd; border-radius: 6px; }
            QPushButton { border-radius: 6px; font-weight: bold; }
            QTabWidget::pane { border: 1px solid #ccc; border-radius: 6px; background: white; }
            QTabBar::tab { background: #e0e0e0; padding: 10px 20px; font-weight: bold; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px;}
            QTabBar::tab:selected { background: #3498db; color: white; }
        """)

        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(20, 15, 20, 15)

        title = QLabel('TRÌNH DỊCH PHỤ ĐỀ BẰNG AI')
        title.setFont(QFont('Arial', 18, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(title)

        self.lbl_promo = QLabel('Ủng hộ kênh TikTok: <a href="https://www.tiktok.com/@vuakhi27" style="color: #e67e22; text-decoration: none;">@vuakhi27</a>')
        self.lbl_promo.setOpenExternalLinks(True)
        self.lbl_promo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(self.lbl_promo)
        main_layout.addSpacing(10)

        self.tabs = QTabWidget()

        # ============================================================
        # TAB 1: DỊCH PHỤ ĐỀ
        # ============================================================
        tab1 = QWidget()
        layout1 = QVBoxLayout(tab1)
        layout1.setContentsMargins(15, 15, 15, 15)

        api_header_layout = QHBoxLayout()
        lbl_api = QLabel("🔑 API Keys Gemini:")
        lbl_api.setStyleSheet("font-weight: bold;")
        api_header_layout.addWidget(lbl_api)

        lbl_api_hint = QLabel("(Mỗi dòng 1 key)")
        lbl_api_hint.setStyleSheet("color: #27ae60; font-size: 11px; font-style: italic;")
        lbl_api_hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        api_header_layout.addWidget(lbl_api_hint)
        layout1.addLayout(api_header_layout)

        from PyQt6.QtWidgets import QTextEdit
        self.api_input = QTextEdit()
        self.api_input.setFixedHeight(72)
        self.api_input.setPlaceholderText(
            "AIzaSy...key1\nAIzaSy...key2\nAIzaSy...key3"
        )
        self.api_input.setStyleSheet(
            "background-color: white; color: black; padding: 8px; "
            "border: 1px solid #ddd; border-radius: 6px; font-family: monospace;"
        )
        saved_keys = self.settings.value("api_keys", "")
        if isinstance(saved_keys, list):
            saved_keys = "\n".join([str(k) for k in saved_keys])
        self.api_input.setText(str(saved_keys))
        layout1.addWidget(self.api_input)

        cfg_layout = QHBoxLayout()

        v_trans_mode = QVBoxLayout()
        v_trans_mode.addWidget(QLabel("🤖 Chế độ dịch:"))
        self.combo_trans_mode = QComboBox()
        self.combo_trans_mode.addItem("Dịch AI (Chất lượng)", "AI")
        self.combo_trans_mode.addItem("Dịch GG + Từ điển (Nhanh)", "GG")
        self.combo_trans_mode.addItem("Dịch AI Qwen (Offline)", "OLLAMA")
        self.combo_trans_mode.currentIndexChanged.connect(self.update_worker_mode)
        v_trans_mode.addWidget(self.combo_trans_mode)

        v_topic = QVBoxLayout()
        v_topic.addWidget(QLabel("🎯 Thể loại:"))
        self.combo_topic = QComboBox()
        self.combo_topic.addItems([
            "Đô thị Tu Tiên", "Dịch Cơ Bản",
            "Tu Tiên / Kiếm Hiệp", "Phim Hài / Lầy Lội",
            "Review / Bán Hàng", "Kinh Dị / Giật Gân"
        ])
        v_topic.addWidget(self.combo_topic)

        v_speed = QVBoxLayout()
        v_speed.addWidget(QLabel("⚡ Tốc độ:"))
        self.combo_mode = QComboBox()
        self.combo_mode.addItem("Tiêu chuẩn (30 câu/lần)", 30)
        self.combo_mode.addItem("Cẩn thận (10 câu/lần)", 10)
        self.combo_mode.addItem("Thần tốc (50 câu/lần)", 50)
        v_speed.addWidget(self.combo_mode)

        v_voice = QVBoxLayout()
        v_voice.addWidget(QLabel("🗣️ Giọng đọc AI:"))
        self.combo_voice = QComboBox()
        self.combo_voice.addItem("👩 Nữ (Hoài My)", "vi-VN-HoaiMyNeural")
        self.combo_voice.addItem("👨 Nam (Nam Minh)", "vi-VN-NamMinhNeural")
        v_voice.addWidget(self.combo_voice)

        cfg_layout.addLayout(v_trans_mode)
        cfg_layout.addLayout(v_topic)
        cfg_layout.addLayout(v_speed)
        cfg_layout.addLayout(v_voice)
        layout1.addLayout(cfg_layout)

        self.check_audio = QCheckBox("🔥 Tự động tạo Voice AI")
        self.check_audio.setStyleSheet("color: #e67e22; font-weight: bold;")
        self.check_audio.setChecked(True)
        layout1.addWidget(self.check_audio)

        layout1.addWidget(QLabel("📁 Nguồn file:"))
        file_frame = QFrame()
        file_layout = QHBoxLayout(file_frame)
        file_layout.setContentsMargins(0,0,0,0)

        self.btn_browse = QPushButton("📁 Chọn .SRT")
        self.btn_browse.setStyleSheet("background-color: #3498db; color: white; padding: 10px;")
        self.btn_browse.clicked.connect(self.browse_srt)

        self.btn_video = QPushButton("🎬 Chọn Video")
        self.btn_video.setStyleSheet("background-color: #e67e22; color: white; padding: 10px;")
        self.btn_video.clicked.connect(self.browse_video)

        self.btn_capcut = QPushButton("🔥 Quét CapCut")
        self.btn_capcut.setStyleSheet("background-color: #9b59b6; color: white; padding: 10px;")
        self.btn_capcut.clicked.connect(self.browse_capcut)

        file_layout.addWidget(self.btn_browse)
        file_layout.addWidget(self.btn_video)
        file_layout.addWidget(self.btn_capcut)
        layout1.addWidget(file_frame)

        self.lbl_file = QLabel("Chưa chọn file")
        self.lbl_file.setStyleSheet("color: #7f8c8d; font-style: italic;")
        layout1.addWidget(self.lbl_file)

        self.progress_bar = QProgressBar()
        layout1.addWidget(self.progress_bar)

        self.lbl_status = QLabel("Sẵn sàng")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout1.addWidget(self.lbl_status)

        control_layout = QHBoxLayout()
        self.btn_start = QPushButton("🚀 BẮT ĐẦU XỬ LÝ")
        self.btn_start.setFont(QFont('Arial', 12, QFont.Weight.Bold))
        self.btn_start.setStyleSheet("background-color: #e74c3c; color: white; padding: 15px;")
        self.btn_start.clicked.connect(self.start_process)

        self.btn_pause = QPushButton("⏸ TẠM DỪNG")
        self.btn_pause.setFont(QFont('Arial', 12, QFont.Weight.Bold))
        self.btn_pause.setStyleSheet("background-color: #95a5a6; color: white; padding: 15px;")
        self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_pause.setEnabled(False)

        control_layout.addWidget(self.btn_start, 2)
        control_layout.addWidget(self.btn_pause, 1)
        layout1.addLayout(control_layout)

        self.btn_cleanup = QPushButton("🧹 ĐÃ NGHE THỬ OK - DỌN DẸP RÁC WORKSPACE")
        self.btn_cleanup.setFont(QFont('Arial', 11, QFont.Weight.Bold))
        self.btn_cleanup.setStyleSheet("background-color: #f39c12; color: white; padding: 10px;")
        self.btn_cleanup.clicked.connect(self.cleanup_workspace)
        self.btn_cleanup.hide()
        layout1.addWidget(self.btn_cleanup)

        # ============================================================
        # TAB 2: ĐỒNG BỘ AUDIO CAPCUT TTS
        # ============================================================
        tab2 = QWidget()
        layout2 = QVBoxLayout(tab2)
        layout2.setContentsMargins(30, 40, 30, 40)
        layout2.setAlignment(Qt.AlignmentFlag.AlignTop)

        sync_title = QLabel("🎵 ĐỒNG BỘ AUDIO CAPCUT TTS")
        sync_title.setFont(QFont('Arial', 14, QFont.Weight.Bold))
        sync_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sync_title.setStyleSheet("color: #2980b9;")
        layout2.addWidget(sync_title)

        sync_desc = QLabel("Ghép audio Text-to-Speech của CapCut thành 1 file MP3\nđồng bộ hoàn hảo với timeline video gốc.")
        sync_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sync_desc.setStyleSheet("color: #7f8c8d; font-size: 12px;")
        layout2.addWidget(sync_desc)
        layout2.addSpacing(20)

        sync_file_frame = QFrame()
        sync_file_frame.setStyleSheet("background: #ecf0f1; border-radius: 8px; padding: 10px;")
        sync_file_layout = QVBoxLayout(sync_file_frame)

        self.btn_sync_browse = QPushButton("📂 CHỌN DỰ ÁN CAPCUT")
        self.btn_sync_browse.setStyleSheet("background-color: #8e44ad; color: white; padding: 12px; font-size: 13px;")
        self.btn_sync_browse.clicked.connect(self.browse_capcut_sync)
        sync_file_layout.addWidget(self.btn_sync_browse)

        self.lbl_sync_file = QLabel("Chưa chọn project...")
        self.lbl_sync_file.setStyleSheet("color: #34495e; font-weight: bold; padding-top: 5px;")
        self.lbl_sync_file.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_sync_file.setWordWrap(True)
        sync_file_layout.addWidget(self.lbl_sync_file)
        
        layout2.addWidget(sync_file_frame)
        layout2.addSpacing(20)

        self.sync_progress = QProgressBar()
        layout2.addWidget(self.sync_progress)

        self.lbl_sync_status = QLabel("Sẵn sàng đồng bộ")
        self.lbl_sync_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_sync_status.setStyleSheet("color: #7f8c8d; font-size: 12px;")
        layout2.addWidget(self.lbl_sync_status)
        layout2.addSpacing(10)

        self.btn_sync_start = QPushButton("🎶 BẮT ĐẦU GHÉP AUDIO")
        self.btn_sync_start.setFont(QFont('Arial', 13, QFont.Weight.Bold))
        self.btn_sync_start.setStyleSheet("background-color: #2980b9; color: white; padding: 15px;")
        self.btn_sync_start.clicked.connect(self.start_audio_sync)
        layout2.addWidget(self.btn_sync_start)

        self.tabs.addTab(tab1, "📝 DỊCH PHỤ ĐỀ")
        self.tabs.addTab(tab2, "🎵 ĐỒNG BỘ AUDIO")
        
        main_layout.addWidget(self.tabs)
        self.setLayout(main_layout)

    def browse_srt(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Chọn file .srt", "", "SRT Files (*.srt)")
        if filename:
            self.file_path = filename
            self.lbl_file.setText(os.path.basename(filename))

    def browse_video(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Chọn Video", "", "Video Files (*.mp4 *.mkv *.avi *.mov)")
        if filename:
            self.file_path = filename
            self.lbl_file.setText(os.path.basename(filename))

    def browse_capcut(self):
        capcut_dir = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'CapCut', 'User Data', 'Projects', 'com.lveditor.draft')
        filename, _ = QFileDialog.getOpenFileName(self, "Chọn draft_content.json", capcut_dir, "JSON (*.json)")
        if filename:
            self.file_path = filename
            self.lbl_file.setText(f"[CapCut] {os.path.basename(os.path.dirname(filename))}")

    def convert_json_to_srt(self, json_path, srt_path):
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        texts = {}
        for item in data.get('materials', {}).get('texts', []):
            raw_content = item.get('content', '')
            try:
                if raw_content.strip().startswith('{'):
                    parsed_json = json.loads(raw_content)
                    clean_text = parsed_json.get('text', raw_content)
                else:
                    clean_text = raw_content
            except:
                clean_text = re.sub(r'<[^>]+>', '', raw_content)
            texts[item['id']] = clean_text.replace('\n', ' ').strip()

        raw_subs = []
        for track in data.get('tracks', []):
            if track.get('type') == 'text':
                for seg in track.get('segments', []):
                    if seg.get('material_id') in texts:
                        val = texts[seg['material_id']]
                        start = seg.get('target_timerange', {}).get('start', 0)
                        end = start + seg.get('target_timerange', {}).get('duration', 0)
                        if val:
                            raw_subs.append((start, end, val))

        raw_subs.sort(key=lambda x: x[0])

        def fmt(us):
            s, ms = divmod(us, 1000000)
            m, s = divmod(s, 60)
            h, m = divmod(m, 60)
            return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(ms/1000):03d}"

        srt_content = [f"{idx+1}\n{fmt(s)} --> {fmt(e)}\n{v}\n" for idx, (s, e, v) in enumerate(raw_subs)]
        with open(srt_path, 'w', encoding='utf-8') as f:
            f.write("\n".join(srt_content))

    def update_worker_mode(self):
        if hasattr(self, 'worker') and self.worker.isRunning():
            self.worker.set_translation_mode(self.combo_trans_mode.currentData())

    def toggle_pause(self):
        if hasattr(self, 'worker') and self.worker.isRunning():
            is_paused = self.worker.toggle_pause()
            if is_paused:
                self.btn_pause.setText("▶ TIẾP TỤC")
                self.btn_pause.setStyleSheet("background-color: #2ecc71; color: white; padding: 15px;")
                self.lbl_status.setText("Đang tạm dừng...")
            else:
                self.btn_pause.setText("⏸ TẠM DỪNG")
                self.btn_pause.setStyleSheet("background-color: #f39c12; color: white; padding: 15px;")
                self.lbl_status.setText("Đang tiếp tục xử lý...")

    def start_process(self):
        raw_keys_text = self.api_input.toPlainText().strip()
        
        clean_text = raw_keys_text.replace(',', '\n')
        api_keys = [k.strip() for k in clean_text.splitlines() if k.strip()]

        if not api_keys or not self.file_path:
            return QMessageBox.warning(
                self, "Lỗi",
                "Vui lòng nhập ít nhất 1 API Key và chọn file nguồn!"
            )

        self.settings.setValue("api_keys", raw_keys_text)

        save_path, _ = QFileDialog.getSaveFileName(self, "Lưu file tại", "Vietsub_Result.srt", "SRT (*.srt)")
        if not save_path:
            return

        work_file = self.file_path

        if self.file_path.endswith('.json'):
            self.convert_json_to_srt(self.file_path, "temp_work.srt")
            work_file = "temp_work.srt"

        self.btn_start.setEnabled(False)
        self.btn_start.setStyleSheet("background-color: #95a5a6; color: white; padding: 15px;")
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("⏸ TẠM DỪNG")
        self.btn_pause.setStyleSheet("background-color: #f39c12; color: white; padding: 15px;")
        self.btn_cleanup.hide()

        self.worker = TranslationWorker(
            work_file, save_path,
            api_keys,
            self.combo_topic.currentText(),
            self.combo_mode.currentData(),
            self.check_audio.isChecked(),
            self.combo_voice.currentData(),
            self.combo_trans_mode.currentData()
        )

        self.worker.progress_update.connect(self.progress_bar.setValue)
        self.worker.status_update.connect(self.lbl_status.setText)
        self.worker.finished_success.connect(self.done)
        self.worker.finished_error.connect(self.err)
        self.worker.start()

    def done(self, path):
        self.btn_start.setEnabled(True)
        self.btn_start.setStyleSheet("background-color: #e74c3c; color: white; padding: 15px;")
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("⏸ TẠM DỪNG")
        self.btn_pause.setStyleSheet("background-color: #95a5a6; color: white; padding: 15px;")
        self.current_save_path = path

        for tmp in ["temp_work.srt", "temp_whisper.srt"]:
            if os.path.exists(tmp):
                os.remove(tmp)

        msg = f"Hoàn tất!\n- File Sub: {path}"
        if self.check_audio.isChecked():
            msg += f"\n- File Audio: {path.replace('.srt', '_FULL_VOICE.mp3')}"
            self.btn_cleanup.show()
        QMessageBox.information(self, "Thành công", msg)

    def cleanup_workspace(self):
        if hasattr(self, 'current_save_path') and self.current_save_path:
            workspace_dir = self.current_save_path + "_workspace"
            if os.path.exists(workspace_dir):
                try:
                    shutil.rmtree(workspace_dir)
                    QMessageBox.information(self, "Thành công", "Đã dọn dẹp sạch sẽ ổ cứng!")
                    self.btn_cleanup.hide()
                    self.lbl_status.setText("Đã dọn sạch Workspace. Sẵn sàng cho dự án mới.")
                except Exception as e:
                    QMessageBox.critical(self, "Lỗi", f"Không thể xóa thư mục: {e}")
            else:
                QMessageBox.information(self, "Thông báo", "Không tìm thấy rác.")
                self.btn_cleanup.hide()

    def err(self, m):
        self.btn_start.setEnabled(True)
        self.btn_start.setStyleSheet("background-color: #e74c3c; color: white; padding: 15px;")
        self.btn_pause.setEnabled(False)
        self.btn_pause.setStyleSheet("background-color: #95a5a6; color: white; padding: 15px;")
        QMessageBox.critical(self, "Lỗi", m)

    def browse_capcut_sync(self):
        capcut_dir = os.path.join(
            os.environ.get('LOCALAPPDATA', ''),
            'CapCut', 'User Data', 'Projects', 'com.lveditor.draft'
        )
        filename, _ = QFileDialog.getOpenFileName(
            self, "Chọn draft_content.json của Project CapCut",
            capcut_dir, "JSON (*.json)"
        )
        if filename:
            self.sync_json_path = filename
            project_name = os.path.basename(os.path.dirname(filename))
            self.lbl_sync_file.setText(f"[{project_name}]  {os.path.basename(filename)}")
            self.lbl_sync_status.setText("✅ Đã chọn project. Bấm 'Bắt Đầu Đồng Bộ' để chạy.")

    def start_audio_sync(self):
        if not self.sync_json_path:
            QMessageBox.warning(
                self, "Thiếu file",
                "Vui lòng chọn file draft_content.json của project CapCut trước!"
            )
            return

        output_path, _ = QFileDialog.getSaveFileName(
            self, "Lưu file audio đồng bộ",
            "CapCut_TTS_Synced.mp3", "MP3 (*.mp3)"
        )
        if not output_path:
            return

        self.btn_sync_start.setEnabled(False)
        self.btn_sync_start.setStyleSheet(
            "background-color: #95a5a6; color: white; padding: 13px; border-radius: 6px;"
        )
        self.sync_progress.setValue(0)
        self.lbl_sync_status.setText("⏳ Đang khởi động...")

        self.sync_worker = CapCutAudioSyncWorker(self.sync_json_path, output_path)
        self.sync_worker.progress_update.connect(self.sync_progress.setValue)
        self.sync_worker.status_update.connect(self.lbl_sync_status.setText)
        self.sync_worker.finished_success.connect(self._on_sync_done)
        self.sync_worker.finished_error.connect(self._on_sync_err)
        self.sync_worker.start()

    def _on_sync_done(self, output_path: str):
        self.btn_sync_start.setEnabled(True)
        self.btn_sync_start.setStyleSheet(
            "background-color: #2980b9; color: white; padding: 13px; border-radius: 6px;"
        )
        self.lbl_sync_status.setText("✅ Đồng bộ hoàn tất!")
        QMessageBox.information(
            self, "Thành Công",
            f"✅ Đồng bộ audio CapCut TTS hoàn tất!\n\nFile đã lưu tại:\n{output_path}\n\n"
            f"Hãy import file MP3 này vào CapCut và ghép với video gốc."
        )

    def _on_sync_err(self, error_msg: str):
        self.btn_sync_start.setEnabled(True)
        self.btn_sync_start.setStyleSheet(
            "background-color: #2980b9; color: white; padding: 13px; border-radius: 6px;"
        )
        self.lbl_sync_status.setText("❌ Gặp lỗi — xem chi tiết bên dưới")
        QMessageBox.critical(self, "Lỗi Đồng Bộ Audio", error_msg)


# ==========================================
# KHỞI ĐỘNG
# ==========================================
if __name__ == '__main__':
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    login_window = LoginWindow()
    main_window = SubtitleApp()

    def open_main_app():
        login_window.close()
        main_window.show()

    login_window.login_success.connect(open_main_app)
    login_window.show()
    sys.exit(app.exec())