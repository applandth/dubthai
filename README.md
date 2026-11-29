<p align="center"><img src="assets/icon-256.png" width="96" alt="DubThai"></p>
<h1 align="center">DubThai</h1>
<p align="center"><b>ดูหนังแล้วได้เสียงพากย์ไทยจาก AI ที่รันบนคอมของคุณเอง</b><br>
Netflix • YouTube • Disney+ • Prime Video</p>

<p align="center">
  <a href="https://github.com/applandth/dubthai/releases/latest/download/DubThai-Setup.exe">
    <img src="https://img.shields.io/badge/ดาวน์โหลดตัวติดตั้ง-DubThai--Setup.exe-4f7dff?style=for-the-badge&logo=windows&logoColor=white" alt="ดาวน์โหลดตัวติดตั้ง"></a>
</p>
<p align="center">
  <a href="https://github.com/applandth/dubthai/releases/latest"><img src="https://img.shields.io/github/v/release/applandth/dubthai?label=เวอร์ชัน" alt="version"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0078d4" alt="Windows 10/11">
  <a href="LICENSE"><img src="https://img.shields.io/badge/ใช้ส่วนตัว-ฟรี-34d399" alt="license"></a>
</p>

> ⚠️ **ยังเป็นเวอร์ชันทดลอง (Beta)** ใช้งานได้แล้ว แต่ยังมีข้อผิดพลาดอยู่บ้าง
> เจอปัญหาแจ้งได้ที่ [Issues](https://github.com/applandth/dubthai/issues) หรือเพจ Facebook **Appland.TH**

![หน้าจอขณะพากย์](docs/screenshots/watch.png)

## ติดตั้ง (3 ขั้นตอน)
1. กดปุ่ม **ดาวน์โหลดตัวติดตั้ง** ด้านบน แล้วเปิดไฟล์ `DubThai-Setup.exe`
   (ถ้า Windows ขึ้น "Windows protected your PC" ให้กด **More info › Run anyway** เพราะโปรแกรมยังไม่ได้ซื้อใบรับรอง)
2. กด Next จนจบ หน้าต่าง **"เตรียมเครื่องให้พร้อมใช้ DubThai"** จะเปิดขึ้น กด **เริ่มติดตั้ง**
   ระบบจะตรวจว่าเครื่องขาดอะไร แล้วติดตั้งให้เองทีละอย่าง (ใช้เวลาประมาณ 20-60 นาที ขึ้นกับความเร็วเน็ต)
3. กด **เปิด DubThai** หรือดับเบิลคลิกไอคอน DubThai บนเดสก์ท็อป

<img src="docs/screenshots/setup.png" width="560" alt="หน้าต่างติดตั้ง">

**สิ่งที่ตัวติดตั้งตรวจและติดตั้งให้ถ้ายังไม่มี:** Python 3.12, Microsoft Visual C++ Runtime, Edge WebView2,
Google Chrome, ไลบรารี AI (PyTorch ฯลฯ), เสียงคนจริง และโมเดล AI ทั้งหมด
ถ้าวันหลังโปรแกรมเปิดไม่ขึ้นหรือมีอะไรหาย: เมนู Start › **DubThai Setup and Repair** หรือในโปรแกรม แท็บ **ตรวจระบบ › ติดตั้งส่วนที่ขาด**

### เครื่องที่ต้องใช้
| | ขั้นต่ำ | แนะนำ |
|---|---|---|
| ระบบ | Windows 10/11 64-bit | Windows 11 |
| การ์ดจอ | NVIDIA 6 GB (เครื่องที่ไม่มีการ์ดจอ NVIDIA ติดตั้งได้ แต่ยังไม่ได้ทดสอบ อาจช้ามาก) | NVIDIA 10 GB ขึ้นไป (เสียงคนจริงตามอารมณ์นักแสดง) |
| แรม | 8 GB | 16 GB ขึ้นไป |
| พื้นที่ว่าง | 25 GB | 30 GB |
| อื่นๆ | อินเทอร์เน็ต (ตอนติดตั้ง), Google Chrome | |

**ตั้งค่าให้เหมาะกับเครื่องเอง:** เปิดครั้งแรก โปรแกรมตรวจการ์ดจอ แรม และซีพียู แล้วตั้งค่าที่พากย์ได้ลื่นให้เอง
ถ้าปรับเองจนหนักเกินเครื่อง จะมีหน้าต่างเตือนก่อน และถ้าปรับแล้วใช้งานไม่ได้ กดปุ่ม **🛠 ใช้ค่าที่แนะนำ** เพื่อกลับไปใช้ค่าที่ใช้งานได้

## วิธีใช้
1. เปิด DubThai เลือกเว็บ (Netflix / YouTube / Disney+) และเลือกว่าหนังเป็นแบบไหน แล้วกด **เริ่มดูพร้อมพากย์**
2. Chrome ของ DubThai จะเปิดขึ้น (ครั้งแรกล็อกอิน Netflix/Disney+ ในหน้าต่างนี้) เลือกเรื่อง **เปิดซับ** แล้วกดเล่น
3. รอเตรียมเสียงพากย์สักครู่ (ค่าเริ่มต้น 2 นาที) หนังจะเริ่มในหน้าต่าง DubThai พร้อมเสียงพากย์ไทย
4. ปรับเสียงได้ระหว่างดู ได้ยินผลทันที ชี้ที่ **i** ข้างการตั้งค่าแต่ละอันเพื่อดูว่ามันทำอะไร

![หน้าแรก](docs/screenshots/home.png)

| | |
|---|---|
| ![ปรับเสียง พร้อมคำอธิบายทุกการตั้งค่า](docs/screenshots/voice.png) | ![ตั้งค่าให้เหมาะกับเครื่อง](docs/screenshots/settings.png) |

### ใช้กับ Chrome ปกติของคุณ (Chrome Extension)
ในโปรแกรม แท็บ **ตั้งค่า › ติดตั้ง Chrome Extension** แล้วทำตามขั้นตอนที่ขึ้น จากนั้นเปิดหน้าหนังใน Chrome กดไอคอน DubThai › **พากย์แท็บนี้**
(Netflix/Disney+ ใน Chrome ปกติภาพจะดำเพราะ DRM ให้ดูผ่านโปรแกรม DubThai แทน YouTube ใช้ได้ทั้งสองแบบ)

## ทำอะไรได้
- **พากย์ไทยจากซับหรือจากเสียงพูด** แปลแบบบทพากย์ด้วย AI บนเครื่อง (Typhoon Translate) สั้น พูดทัน เปลี่ยนสำนวนฝรั่งเป็นสำนวนไทย ดูประโยคก่อนหน้าและถัดไปให้เรื่องต่อเนื่อง
- **เสียงพากย์เหมือนนักแสดงพูดเอง** เสียงคนจริง (F5-TTS-THAI) ได้น้ำเสียง อารมณ์ จังหวะ และเพศตรงกับตัวละคร
- **จำตัวละคร** เปลี่ยนคนพูดก็เปลี่ยนเสียง • **หยุดเว้นจังหวะตรงที่นักแสดงหยุด** • **อ่านแบบภาษาพูด** (ชั้น, มั้ย, เค้า)
- **ลบเสียงพูดภาษาเดิมออก** เหลือเพลงและเสียงประกอบ เหมือนหนังพากย์จริง
- **คำแปลสีเหลืองบนจอ** (เปิด/ปิดได้) และ **ซ่อนซับเดิมของเว็บ** ได้
- **ภาพรอเสียงพากย์** ถ้าเครื่องเตรียมเสียงไม่ทัน ภาพจะหยุดรอแทนการข้ามประโยค
- **ชุดการตั้งค่า** บันทึกไว้ใช้ครั้งต่อไป • ปิดส่วนไหนก็ปิดทั้งหมด ไม่มีโปรแกรมค้างเบื้องหลัง

| แบบการพากย์ | ใช้เมื่อ |
|---|---|
| หนังอังกฤษ มีซับ → พากย์ไทย | แม่นที่สุด (แนะนำ) |
| หนังอังกฤษ ไม่มีซับ → พากย์ไทย | AI ฟังเสียงพูดแล้วแปลเอง |
| หนังภาษาอื่น มีซับไทย → พากย์ไทย | หนังเกาหลี จีน ญี่ปุ่น ที่มีซับไทยแต่ไม่มีเสียงพากย์ไทย |
| หนังไทย มีซับไทย / ไม่มีซับ → พากย์อังกฤษ | ฟังหนังไทยเป็นภาษาอังกฤษ |

**เพิ่มเสียงคนจริงของคุณเอง:** ใส่ `ชื่อ.wav` (คนพูดไทยชัดๆ 2-8 วินาที) กับ `ชื่อ.txt` (ข้อความที่พูด) ในโฟลเดอร์ `voices` ในโฟลเดอร์โปรแกรม
(ใช้เสียงคนอื่นต้องได้รับอนุญาตจากเจ้าของเสียงก่อน)

## ข้อควรรู้
- **Netflix และ Disney+:** ดูผ่านโปรแกรม DubThai และล็อกอินใน Chrome ที่โปรแกรมเปิดให้ (เป็นโปรไฟล์แยก ไม่ปนกับ Chrome ปกติ)
- ระหว่างพากย์ เสียงของ Chrome จะถูกส่งไปที่อุปกรณ์เสียงเสมือน และคืนค่าเองเมื่อปิด ถ้า Chrome ไม่มีเสียง: แท็บตั้งค่า › **Chrome ไม่มีเสียง? กดแก้**
- เล่นเกมหนักๆ พร้อมกันจะทำให้เตรียมเสียงพากย์ไม่ทัน
- ใช้ดูส่วนตัวเท่านั้น ห้ามบันทึกหรือเผยแพร่เนื้อหาที่มีลิขสิทธิ์
- ถอนการติดตั้ง: Settings › Apps › DubThai › Uninstall (ลบทุกอย่างในโฟลเดอร์โปรแกรม โมเดล AI ที่โหลดไว้อยู่ใน `%USERPROFILE%\.cache\huggingface` ลบเองได้)

## ลิขสิทธิ์
[PolyForm Noncommercial 1.0.0](LICENSE): ใช้ส่วนตัว ศึกษา หรือแจกต่อแบบไม่หากำไรได้ฟรี
**ห้ามใช้เชิงพาณิชย์โดยไม่ได้รับอนุญาต** สนใจใช้ในธุรกิจ ดู [COMMERCIAL.md](COMMERCIAL.md)

---

## สำหรับนักพัฒนา

<details>
<summary>ติดตั้งจากซอร์สโค้ด, โครงสร้างไฟล์, คำสั่ง</summary>

### ติดตั้งจากซอร์สโค้ด
```bat
git clone https://github.com/applandth/dubthai.git
cd dubthai
setup.bat            :: หน้าต่างติดตั้ง (หรือ setup.bat console = ทำในหน้าจอคำสั่ง)
DubThai.bat          :: เปิดโปรแกรม
```
สร้างตัวติดตั้งเอง: `powershell -File installer\build.ps1` (ต้องมี Inno Setup 6) ได้ไฟล์ `dist\DubThai-Setup.exe`

### การทำงาน
```
Chrome (โปรไฟล์แยก, ปิด GPU) ──ภาพ──► Windows Graphics Capture ─┐
        └──เสียง──► อุปกรณ์เสียงเสมือน ──► WASAPI loopback ────────┤
                                                                  ▼
          อ่านซับจากหน้าเว็บ / EasyOCR   หรือ   ฟังเสียง (Whisper large-v3-turbo)
                                  ▼
          แปลแบบบทพากย์ (Typhoon Translate 4-bit/เต็ม, NLLB สำรอง)
                                  ▼
  เสียงพากย์ (F5-TTS-THAI ตามเสียงนักแสดง / Edge TTS) + ลบเสียงพูดเดิม (Demucs บนซีพียู)
                                  ▼
       จอหนัง: ภาพและเสียงหน่วงตามบัฟเฟอร์ + เสียงพากย์ + คำแปลบนจอ
```

### โครงสร้างไฟล์
| ไฟล์ / โฟลเดอร์ | หน้าที่ |
|---|---|
| `app.pyw` | หน้าต่างโปรแกรม (pywebview + `ui/`) |
| `run.py` | ตัวพากย์ (หน้าต่างโปรแกรมเรียกใช้ หรือรันเองจาก command line) |
| `DubThai.vbs`, `DubThai.bat` | เปิดโปรแกรมโดยไม่มีหน้าจอดำ (ถ้ายังติดตั้งไม่ครบ จะเปิดหน้าต่างติดตั้งแทน) |
| `setup.bat`, `installer/setup.ps1` | ตรวจเครื่องและติดตั้งส่วนที่ขาด |
| `installer/DubThai.iss`, `installer/build.ps1` | สร้างตัวติดตั้ง `DubThai-Setup.exe` (Inno Setup) |
| `ui/` | หน้าตาโปรแกรม (HTML/CSS/JS) และคำอธิบายการตั้งค่า `ui/info.js` |
| `chrome_extension/` | Chrome Extension (แผงข้างหน้าเว็บ) |
| `dubthai/controller.py` | ตรรกะของหน้าต่างโปรแกรม: การตั้งค่า ชุดการตั้งค่า เริ่ม/หยุดตัวพากย์ |
| `dubthai/optimize.py` | ตรวจสเปกเครื่องและค่าที่แนะนำ |
| `dubthai/lifecycle.py` | ปิดทุกส่วนพร้อมกัน ไม่ให้มีโปรแกรมค้าง |
| `dubthai/sources.py`, `audio_route.py`, `winaudio_policy.py` | จับภาพหน้าต่างและเสียง, เปิด Chrome, ส่งเสียงไปอุปกรณ์เสมือน |
| `dubthai/browser_watch.py`, `ext_bridge.py` | อ่านซับและตำแหน่งวิดีโอจากหน้าเว็บ (DevTools / extension, 127.0.0.1 เท่านั้น) |
| `dubthai/asr.py`, `ocr.py`, `align.py` | ฟังเสียงพูด, อ่านซับจากภาพ, วางเสียงตามจังหวะพูดจริง |
| `dubthai/translate.py`, `spoken.py` | แปลแบบบทพากย์, เขียนแบบออกเสียง + เครื่องหมายเว้นจังหวะ |
| `dubthai/tts.py`, `helpers/f5_server.py` | เสียงพากย์ (F5-TTS-THAI ใน `.venv_f5`, Edge TTS) |
| `dubthai/speakers.py`, `judge.py`, `voice_match.py` | จำตัวละคร, ให้ AI ฟังเลือกรอบที่ชัดที่สุด, จูนเสียงตามนักแสดง |
| `dubthai/voice_remove.py`, `helpers/separate_server.py` | ลบเสียงพูดเดิม (Demucs) |
| `dubthai/mixer.py`, `delay.py`, `player.py`, `thai_text.py` | ผสมเสียง, ดีเลย์/บัฟเฟอร์, จอหนัง, วาดตัวอักษรไทย |
| `dubthai/prefetch.py` | ตรวจ/ดาวน์โหลดโมเดล AI |
| `scripts/console.bat` | เมนูแบบหน้าจอคำสั่ง |
| `tools/` | เครื่องมือนักพัฒนา (ไอคอน รูปหน้าจอ วิดีโอทดสอบ) |
| `assets/`, `docs/screenshots/` | ไอคอน และรูปหน้าจอ |

### ตัวอย่างคำสั่ง
```bat
.venv\Scripts\python run.py --launch https://www.netflix.com --source ocr --in-lang en --out-lang th
.venv\Scripts\python run.py --launch "https://www.youtube.com/watch?v=..." --source asr
.venv\Scripts\python run.py --mode file --input samples\test_en.mp4 --buffer 60
.venv\Scripts\python run.py --list-devices
```
บันทึกการทำงานครั้งล่าสุดอยู่ที่ `logs/last_run.log` (ติดตั้ง: `logs/install.log`)
</details>
