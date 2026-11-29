// DubThai: what every setting does, in plain Thai, shown when the mouse is on its (i) icon.
// The same file is used by the app window (ui/) and the Chrome extension side panel (chrome_extension/).
// Keep the two copies identical.
(() => {
  const INFO = {
    // ---------------- how the movie is dubbed ----------------
    preset: { name: "แบบการพากย์",
      what: "บอกโปรแกรมว่าหนังเรื่องนี้พูดภาษาอะไร มีซับไหม และอยากได้เสียงพากย์ภาษาอะไร",
      tips: ["มีซับในเว็บ: เลือกแบบ \"ซับ + เสียง\" แม่นที่สุด (คำแปลจากซับ จังหวะจากเสียงนักแสดง)",
             "ไม่มีซับ: เลือกแบบ \"เสียง →\" ให้ AI ฟังเสียงพูดแล้วแปลเอง (ช้ากว่าและพลาดได้มากกว่า)",
             "หนังเกาหลี/จีน/ญี่ปุ่นที่มีแต่ซับไทย: เลือก \"ซับไทย → พากย์ไทย\""] },
    voice: { name: "เสียงพากย์",
      what: "เลือกว่าใครเป็นคนพากย์",
      tips: ["เสียงคนจริง: อัดจากคนพูดจริง ฟังเป็นธรรมชาติที่สุด ใช้การ์ดจอ",
             "เสียง Microsoft: เร็ว ชัด ใช้อินเทอร์เน็ต แต่ฟังออกแนวหุ่นยนต์มากกว่า"] },
    url: { name: "ลิงก์หนัง", what: "เว็บที่จะเปิดใน Chrome ของ DubThai วางลิงก์ตรงเรื่องที่อยากดู หรือเลือกเว็บด้านล่างแล้วไปเลือกเรื่องใน Chrome ก็ได้" },
    profile: { name: "ชุดการตั้งค่า",
      what: "เก็บการตั้งค่าทั้งหมดตอนนี้ไว้เป็นชุด ตั้งชื่อเองได้ เช่น \"หนังแอคชั่น\" หรือ \"การ์ตูน\"",
      tips: ["เลือกชุดจากรายการ = ใช้การตั้งค่าชุดนั้นทันที", "กดบันทึกด้วยชื่อเดิม = บันทึกทับ"] },

    // ---------------- sound sliders ----------------
    strength: { name: "เสียงขึ้น-ลงตามนักแสดง",
      what: "ทำให้เสียงพากย์สูงขึ้นตอนนักแสดงเสียงสูง และต่ำลงตอนนักแสดงเสียงต่ำ เช่น ตกใจ ตะโกน กระซิบ",
      up: "เสียงพากย์ขึ้นลงตามนักแสดงมากขึ้น อารมณ์ชัด แต่ถ้ามากไปอาจฟังเพี้ยน",
      down: "เสียงพากย์เรียบๆ เท่ากันทั้งประโยค (0% = ไม่ตามเลย)",
      note: "ใช้กับเสียง Microsoft และเสียงคนจริงที่ปิด \"ให้เสียงพากย์เหมือนนักแสดงพูดเอง\" ไว้" },
    smooth: { name: "ความนุ่มของการขึ้น-ลงเสียง",
      what: "เวลาเสียงพากย์ไต่ขึ้นลงตามนักแสดง จะไต่แบบค่อยเป็นค่อยไป หรือกระโดดตามทันที",
      up: "นุ่ม ไม่สะดุด ฟังสบาย แต่ตามอารมณ์ที่เปลี่ยนเร็วๆ ช้าลง",
      down: "ตามนักแสดงไวขึ้น แต่เสียงอาจกระตุกหรือสั่น",
      note: "มีผลเมื่อเปิด \"เสียงขึ้น-ลงตามนักแสดง\" ไว้" },
    shift: { name: "ปรับเสียงให้สูงขึ้น / ต่ำลง",
      what: "ดันเสียงพากย์ทั้งหมดให้แหลมขึ้นหรือทุ้มลง หน่วยเป็นครึ่งเสียงดนตรี",
      up: "(+) เสียงแหลมขึ้น เด็กลง เหมาะกับตัวละครหญิง/เด็ก",
      down: "(−) เสียงทุ้มขึ้น ดูโตขึ้น เหมาะกับตัวละครชาย",
      note: "ปรับมากเกิน ±3 เสียงจะเริ่มไม่เป็นธรรมชาติ" },
    dynamics: { name: "ดัง-เบาตามนักแสดง",
      what: "นักแสดงตะโกน เสียงพากย์ก็ดังขึ้น นักแสดงกระซิบ เสียงพากย์ก็เบาลง",
      up: "ความดังตามนักแสดงมากขึ้น อารมณ์ชัด",
      down: "เสียงพากย์ดังเท่ากันตลอด ฟังง่ายแต่อารมณ์น้อยลง" },
    duck: { name: "ความดังเสียงหนังตอนมีเสียงพากย์",
      what: "ตอนเสียงพากย์พูดอยู่ ให้เสียงหนังเดิม (รวมเสียงพูดภาษาเดิม) ดังแค่ไหน",
      up: "ได้ยินเสียงเดิมมากขึ้น บรรยากาศดี แต่เสียงพูดภาษาเดิมจะซ้อนเสียงพากย์",
      down: "เสียงหนังเงียบลงตอนพากย์ ได้ยินเสียงพากย์ชัดขึ้น",
      note: "ใช้เฉพาะตอนปิด \"ลบเสียงพูดภาษาเดิมออก\" ถ้าเปิดไว้ เพลงและเสียงประกอบจะดังปกติอยู่แล้ว" },

    // ---------------- switches ----------------
    actor_voice: { name: "ให้เสียงพากย์เหมือนนักแสดงพูดเอง",
      what: "ฟังเสียงนักแสดงในแต่ละประโยค แล้วสร้างเสียงพากย์ไทยที่มีน้ำเสียง อารมณ์ และจังหวะคล้ายนักแสดงคนนั้น",
      on: "ผู้ชายได้เสียงผู้ชาย ผู้หญิงได้เสียงผู้หญิง โกรธ/เศร้า/ตื่นเต้นตามนักแสดง",
      off: "ทุกประโยคใช้เสียงพากย์ที่เลือกไว้เสียงเดียว",
      note: "ใช้ได้กับเสียงคนจริงเท่านั้น ใช้การ์ดจอมาก ถ้าเสียงพากย์มาไม่ทัน ลองปิด" },
    auto_gender: { name: "สลับเสียงชาย/หญิงตามตัวละคร",
      what: "ดูว่าคนที่พูดเป็นผู้ชายหรือผู้หญิง แล้วสลับเสียงพากย์ให้ตรง",
      on: "ตัวละครชายได้เสียงชาย หญิงได้เสียงหญิง สลับทันทีเมื่อเปลี่ยนคนพูด",
      off: "ใช้เสียงที่เลือกไว้เสียงเดียวทั้งเรื่อง",
      note: "ใช้กับเสียง Microsoft (เสียงคนจริงใช้ \"ให้เสียงพากย์เหมือนนักแสดงพูดเอง\" แทน)" },
    remove_voice: { name: "ลบเสียงพูดภาษาเดิมออก",
      what: "แยกเสียงพูดของนักแสดงออกจากเสียงหนัง เหลือแต่เพลงและเสียงประกอบ เหมือนหนังพากย์ไทยจริง",
      on: "ได้ยินแต่เสียงพากย์ + เพลง + เสียงประกอบ ไม่มีเสียงภาษาเดิมซ้อน",
      off: "ได้ยินเสียงภาษาเดิมเบาๆ ใต้เสียงพากย์ (ความดังตั้งได้ที่ \"ความดังเสียงหนังตอนมีเสียงพากย์\")",
      note: "ใช้ซีพียูพอสมควร" },
    timbre: { name: "แปลงเสียง Microsoft ให้คล้ายเสียงนักแสดง (ทดลอง)",
      what: "เอาเสียง Microsoft มาแต่งเนื้อเสียงให้คล้ายนักแสดงคนที่กำลังพูด",
      on: "เสียงพากย์คล้ายนักแสดงขึ้น แต่บางประโยคอาจฟังไม่ชัดหรือแปลกๆ",
      off: "เสียง Microsoft ปกติ ชัดเจน",
      note: "ใช้กับเสียง Microsoft เท่านั้น ยังอยู่ในขั้นทดลอง" },
    thai_subs: { name: "แสดงคำแปลบนจอ",
      what: "แสดงคำแปลเป็นตัวหนังสือสีเหลืองด้านบนภาพ",
      on: "อ่านคำแปลไปพร้อมฟังเสียงพากย์ได้",
      off: "ภาพสะอาด ฟังเสียงพากย์อย่างเดียว",
      note: "กด S ในจอหนังเพื่อเปิด/ปิดก็ได้" },
    hide_web_subs: { name: "ซ่อนซับเดิมของเว็บ",
      what: "ซ่อนซับของ Netflix / YouTube / Disney+ ในภาพ โปรแกรมยังอ่านซับไปแปลได้ตามปกติ",
      on: "ไม่มีซับภาษาเดิมบนภาพ",
      off: "เห็นซับภาษาเดิมด้านล่างภาพ",
      note: "ภาพที่เตรียมไว้ล่วงหน้าแล้วจะยังมีซับอยู่ ซับจะหายหลังจากนั้น / ซับที่ฝังในตัววิดีโอซ่อนไม่ได้" },

    // ---------------- helpers for natural speech ----------------
    pause_marks: { name: "หยุดเว้นจังหวะตรงที่นักแสดงหยุด",
      what: "ถ้านักแสดงหยุดคิดกลางประโยค เสียงพากย์ก็หยุดตรงนั้นด้วย",
      on: "พูดเป็นช่วงๆ เหมือนคนพูดจริง",
      off: "พูดต่อเนื่องรวดเดียวจนจบประโยค" },
    pronounce: { name: "อ่านแบบภาษาพูด",
      what: "ก่อนส่งให้ AI สร้างเสียง เขียนบทพากย์ใหม่ทั้งประโยคเป็นคำอ่าน (ซับบนจอยังสะกดถูกเหมือนเดิม)",
      on: "สวัสดี → สะหวัดดี, กบฏ → กะบด, ฉัน → ชั้น, ไหม → มั้ย, เขา → เค้า",
      off: "ส่งตัวสะกดปกติให้ AI สร้างเสียง คำที่อ่านไม่ตรงตัวเขียนอาจอ่านผิด",
      note: "ใช้กับเสียงคนจริง" },
    speakers: { name: "จำตัวละคร แยกเสียงแต่ละคน",
      what: "จำว่าเสียงในหนังเป็นของตัวละครคนไหน แล้วให้แต่ละคนมีเสียงพากย์ของตัวเองตลอดเรื่อง",
      on: "เปลี่ยนคนพูดเมื่อไร เสียงพากย์เปลี่ยนตามทันที ตัวละครเดิมได้เสียงเดิม",
      off: "ไม่แยกตัวละคร เสียงอาจปนกันระหว่างคนพูด" },
    align: { name: "เริ่ม-จบเสียงพากย์ตรงกับปากนักแสดง",
      what: "ฟังว่านักแสดงเริ่มพูดและหยุดพูดตอนไหนจริงๆ แล้ววางเสียงพากย์ให้ตรง (ซับมักขึ้นก่อนหรือค้างนานกว่าเสียงพูด)",
      on: "เสียงพากย์ออกพร้อมปากนักแสดง ซับที่มีสองคนพูดจะแยกเป็นสองเสียง",
      off: "เสียงพากย์เริ่มตอนซับขึ้นจอ อาจเร็วหรือช้ากว่าปากเล็กน้อย",
      note: "ใช้ในแบบที่มีซับ" },
    eq: { name: "ปรับเสียงพากย์ให้กลืนกับฉาก",
      what: "แต่งย่านเสียงทุ้ม-แหลมของเสียงพากย์ให้เหมือนอยู่ในฉากเดียวกับหนัง และลดเสียงแหลมแบบ AI",
      on: "เสียงพากย์กลืนกับหนัง ไม่โดดออกมา",
      off: "เสียงพากย์ใสแบบห้องอัด ชัดแต่ดูแยกจากหนัง" },
    best_of: { name: "สร้างเสียงหลายรอบ เลือกรอบที่ชัดที่สุด",
      what: "สร้างเสียงพากย์ประโยคเดียวกันหลายรอบ แล้วให้ AI ฟังเลือกรอบที่อ่านถูกและชัดที่สุด",
      on: "เสียงชัดขึ้น อ่านผิดน้อยลง",
      off: "สร้างรอบเดียว เร็วกว่า ใช้การ์ดจอน้อยกว่า",
      note: "ใช้เวลาว่างจากการเตรียมเสียงล่วงหน้า ยิ่งเตรียมไว้นาน ยิ่งได้หลายรอบ" },
    lookahead: { name: "อ่านประโยคถัดไปก่อนแปล",
      what: "ก่อนแปลแต่ละประโยค ให้ AI ดูประโยคก่อนหน้าและประโยคถัดไปด้วย",
      on: "แปลต่อเนื่องเป็นเรื่องเดียวกัน ใช้คำเรียกตัวละครถูกต้อง",
      off: "แปลทีละประโยคทันที เร็วกว่าแต่บางทีความหมายไม่ต่อกัน" },

    // ---------------- other settings ----------------
    f5_model: { name: "รุ่นของเสียงคนจริง",
      what: "เลือกรุ่นของ AI ที่สร้างเสียงคนจริง",
      tips: ["V1: น้ำเสียงเป็นธรรมชาติที่สุด แต่บางคำอาจอ่านผิด", "V2: อ่านคำถูกมากกว่า น้ำเสียงเรียบกว่าเล็กน้อย"],
      note: "เปลี่ยนแล้วมีผลตอนเริ่มพากย์ครั้งถัดไป" },
    buffer: { name: "เวลาเตรียมเสียงก่อนหนังเริ่ม",
      what: "ให้โปรแกรมเตรียมเสียงพากย์ไว้ล่วงหน้าก่อนเริ่มฉายหนัง (หนังจะเริ่มช้ากว่าในเว็บเท่าเวลานี้)",
      up: "รอนานขึ้นตอนเริ่ม แต่เสียงดีขึ้น แปลดีขึ้น ไม่มีประโยคตกหล่น",
      down: "เริ่มดูได้เร็ว แต่บางประโยคอาจพากย์ไม่ทันหรือข้ามไป",
      note: "แนะนำ 2 นาที" },
    layout: { name: "ตำแหน่งจอหนัง",
      tips: ["จอรวมในหน้าต่างนี้: หนังเล่นในหน้าต่าง DubThai มีแผงปรับเสียงอยู่ข้างๆ",
             "จอดูหนังแยก: เปิดหนังเป็นหน้าต่างของตัวเอง ย้ายไปจออื่นหรือเต็มจอได้อิสระ"] },
    fullscreen: { name: "เปิดจอหนังแบบเต็มจอ", what: "เมื่อหนังเริ่ม ให้จอหนังขยายเต็มจอทันที", note: "ใช้กับแบบ \"จอดูหนังแยก\"" },
    quality: { name: "เน้นคุณภาพ หรือเน้นเร็ว",
      tips: ["คุณภาพสูงสุด: ใช้ AI แปลตัวใหญ่ รอให้ซับจบก่อนแปล ได้คำแปลดีที่สุด",
             "เร็ว: ใช้ AI แปลตัวเล็ก พากย์ทันทีที่ซับขึ้น ดีเลย์น้อยแต่คำแปลด้อยกว่า"] },
    translator: { name: "ขนาดตัวแปลภาษา",
      what: "ตัวแปลภาษา AI ใช้หน่วยความจำการ์ดจอมาก เลือกขนาดให้พอดีกับการ์ดจอ",
      tips: ["อัตโนมัติ: เลือกให้เองตามการ์ดจอ (แนะนำ)",
             "ประหยัดการ์ดจอ: ใช้ ~3 GB ความเร็วเท่าเดิม คำแปลด้อยลงเล็กน้อย",
             "เต็มขนาด: ใช้ ~8 GB คำแปลดีที่สุด ต้องมีการ์ดจอ 16 GB ขึ้นไป"],
      note: "การ์ดจอเต็ม = ทุกอย่างช้าลงมาก จนพากย์ไม่ทันและไม่มีเสียงพากย์ / มีผลตอนเริ่มพากย์ครั้งถัดไป" },
    optimize: { name: "ปรับให้เหมาะกับเครื่องนี้",
      what: "โปรแกรมตรวจการ์ดจอ แรม และซีพียูของเครื่องนี้ แล้วตั้งค่าที่พากย์ได้ลื่นและทัน ทำให้เองตอนเปิดครั้งแรก",
      note: "ถ้าปรับเองจนหนักกว่าที่แนะนำ โปรแกรมจะเตือนก่อนทุกครั้ง กดปุ่มนี้เพื่อกลับไปใช้ค่าที่แนะนำ" },
    extension: { name: "Chrome Extension",
      what: "ใช้ DubThai กับ Chrome ปกติของคุณ (ที่ล็อกอินไว้แล้ว) กดพากย์จากแผงข้างหน้าเว็บได้เลย",
      note: "ต้องเปิดโปรแกรม DubThai ไว้ด้วย" },
    fix_audio: { name: "Chrome ไม่มีเสียง?",
      what: "ถ้าปิด DubThai ไม่ปกติ เสียงของ Chrome อาจยังถูกส่งไปที่อื่น ปุ่มนี้คืนเสียงของ Chrome ให้เหมือนเดิม" },
    status: { name: "สถานะ", what: "เปิดหน้าต่างสถานะที่มุมซ้ายล่าง: ดีเลย์ภาพ ความเร็วในการเตรียมเสียง จำนวนประโยค และปุ่มลัดทั้งหมด" },
    newtitle: { name: "เปลี่ยนเรื่อง", what: "ทิ้งเสียงที่เตรียมไว้ของเรื่องนี้ แล้วรอเรื่องใหม่ เลือกเรื่องใหม่ใน Chrome แล้วกดเล่น ระบบจะเริ่มเตรียมเสียงใหม่ให้เอง" },
    chrome: { name: "แสดง/ซ่อน Chrome", what: "เรียกหน้าต่าง Chrome ออกมา เพื่อเลือกเรื่อง เลือกซับ หรือล็อกอิน กดอีกครั้งเพื่อซ่อน", note: "อย่ากดหยุดหนังใน Chrome ให้กด หยุดชั่วคราว ในโปรแกรมแทน" },
    checks: { name: "ความพร้อมของเครื่อง", what: "ตรวจว่าเครื่องมีของที่ต้องใช้ครบ: การ์ดจอ อุปกรณ์เสียง อินเทอร์เน็ต โมเดล AI และ Chrome ถ้ามีอันไหนขึ้นสีแดง กดปุ่มข้างๆ เพื่อแก้" },
  };

  const css = `
  .info { display:inline-grid; place-items:center; width:16px; height:16px; margin-left:6px; border-radius:50%;
    font:italic 700 11px/1 Georgia, serif; color:#9fb6ff; background:rgba(79,125,255,.16); border:1px solid rgba(120,140,255,.35);
    cursor:help; vertical-align:middle; flex:none; user-select:none; }
  .info:hover { background:#4f7dff; color:#fff; }
  #dtTip { position:fixed; z-index:9999; max-width:300px; background:#161b29; color:#e9ecf5; border:1px solid rgba(255,255,255,.16);
    border-radius:12px; padding:11px 13px; font:12.5px/1.55 "Leelawadee UI","Segoe UI",sans-serif; box-shadow:0 14px 40px rgba(0,0,0,.5);
    pointer-events:none; opacity:0; transition:opacity .12s; }
  #dtTip.show { opacity:1; }
  #dtTip b.t { display:block; font-size:13.5px; margin-bottom:4px; color:#fff; }
  #dtTip p { margin:4px 0 0; }
  #dtTip .k { color:#9fb6ff; font-weight:700; }
  #dtTip .n { color:#fbbf24; }
  #dtTip ul { margin:4px 0 0; padding-left:16px; }`;
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  function html(key) {
    const i = INFO[key];
    if (!i) return "";
    let h = `<b class="t">${esc(i.name)}</b>`;
    if (i.what) h += `<p>${esc(i.what)}</p>`;
    if (i.tips) h += `<ul>${i.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`;
    if (i.up) h += `<p><span class="k">ปรับขึ้น:</span> ${esc(i.up)}</p>`;
    if (i.down) h += `<p><span class="k">ปรับลง:</span> ${esc(i.down)}</p>`;
    if (i.on) h += `<p><span class="k">เปิด:</span> ${esc(i.on)}</p>`;
    if (i.off) h += `<p><span class="k">ปิด:</span> ${esc(i.off)}</p>`;
    if (i.note) h += `<p class="n">${esc(i.note)}</p>`;
    return h;
  }

  let tip = null, cur = null;
  function place(e) {
    if (!tip) return;
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    // keep the box inside the area it was opened from (the movie picture covers the middle of the app window)
    const area = cur && cur.closest("[data-tip-area]");
    const r = area ? area.getBoundingClientRect() : { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
    let x = e.clientX + pad, y = e.clientY + pad;
    if (x + w > r.right - 4) x = e.clientX - w - pad;
    if (x < r.left + 4) x = Math.max(r.left + 4, Math.min(r.right - w - 4, e.clientX - w / 2));
    if (y + h > innerHeight - 4) y = e.clientY - h - pad;
    tip.style.left = `${Math.max(4, x)}px`;
    tip.style.top = `${Math.max(4, y)}px`;
  }
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest && e.target.closest(".info");
    if (!el || el === cur) return;
    cur = el;
    if (!tip) { tip = document.createElement("div"); tip.id = "dtTip"; document.body.appendChild(tip); }
    tip.innerHTML = html(el.dataset.info);
    tip.classList.add("show");
    place(e);
  });
  document.addEventListener("mousemove", (e) => { if (cur) place(e); });
  document.addEventListener("mouseout", (e) => {
    if (!cur || (e.relatedTarget && cur.contains(e.relatedTarget))) return;
    if (e.target.closest && e.target.closest(".info") === cur) { cur = null; if (tip) tip.classList.remove("show"); }
  });
  // the (i) sits inside clickable labels: looking at the help must not flip the switch
  document.addEventListener("click", (e) => {
    if (e.target.closest && e.target.closest(".info")) { e.preventDefault(); e.stopPropagation(); }
  }, true);

  window.DT_INFO = INFO;
  // settings that cost more when turned up (true / later in the list = heavier) - same as dubthai/optimize.py
  const HEAVY = { actor_voice: "bool", best_of: "bool", remove_voice: "bool", timbre: "bool",
                  quality: ["fast", "high"], translator: ["4bit", "full"], voice_kind: ["edge", "f5"] };
  const LABEL = { actor_voice: "ให้เสียงพากย์เหมือนนักแสดงพูดเอง", best_of: "สร้างเสียงหลายรอบ",
                  remove_voice: "ลบเสียงพูดภาษาเดิมออก", timbre: "แปลงเสียง Microsoft ให้คล้ายนักแสดง",
                  quality: "คุณภาพสูงสุด", translator: "ตัวแปลภาษาเต็มขนาด", voice_kind: "เสียงคนจริง",
                  buffer: "เวลาเตรียมเสียงก่อนหนังเริ่ม" };
  // -> null (fine) or the reason this change is too heavy for this PC (rec = what optimize.py recommended)
  window.dtHeavy = (rec, key, val) => {
    if (!rec || !rec.settings) return null;
    if (key === "voice") { key = "voice_kind"; val = String(val || "").startsWith("f5:") ? "f5" : "edge"; }
    if (key === "translator" && val === "auto") return null;
    const lim = (rec.limits || {})[key];
    const want = key === "buffer" ? rec.max_buffer : rec.settings[key];
    if (want === undefined) return null;
    const kind = HEAVY[key];
    let heavy = false;
    if (key === "buffer") heavy = Number(val || 0) > Number(want);
    else if (kind === "bool") heavy = !!val && !want;
    else if (Array.isArray(kind)) heavy = kind.indexOf(val) > kind.indexOf(want);
    if (!heavy) return null;
    const why = (lim && lim[1]) || "หนักกว่าที่แนะนำสำหรับเครื่องนี้";
    return `"${LABEL[key] || key}" เกินค่าที่แนะนำสำหรับเครื่องนี้ (${rec.summary})\n\n${why}\n\n` +
           "ถ้าเปลี่ยน อาจทำให้พากย์ไม่ทัน ไม่มีเสียงพากย์ ภาพกระตุก หรือเครื่องหน่วง";
  };
  window.infoIcon = (key) => (INFO[key] ? `<i class="info" data-info="${key}">i</i>` : "");
  window.infoName = (key, fallback) => (INFO[key] ? INFO[key].name : fallback);
  // static pages: <span data-info-after="key">Label</span> -> label + (i)
  function scan(root = document) {
    root.querySelectorAll("[data-info-after]").forEach((el) => {
      if (el.querySelector(":scope > .info")) return;
      el.insertAdjacentHTML("beforeend", window.infoIcon(el.dataset.infoAfter));
    });
  }
  window.infoScan = scan;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => scan());
  else scan();
})();
