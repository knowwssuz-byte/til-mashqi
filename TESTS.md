# Mahalliy tekshiruv

Asos main 27f608de47449a34f5f34712d6d58e0f5c97c825. Vercel production metama’lumoti va jonli index.html SHA-256 shu nusxaga mos tushdi. vercel.json o‘zgarmadi. /admin, /c/:key va /api/practice yo‘llari saqlandi.

- Playwright Chromium 320, 360, 390, 430, 768, 1024, 1440 px. Sun’iy hisob orqali kirish, ro‘yxat, chiqish, parol ko‘rsatish, mehmon CEFR/IELTS, strelka, chegaralar, Esc va fokus, katalog, profil, balans, to‘ldirish usullari, referal nusxalash, past va yetarli balans, bekor qilish hamda mahalliy PDF preview o‘tdi. Tekshirilgan sahifalarda gorizontal scroll aniqlanmadi. HTTP so‘rovlar lokal fixture bilan cheklangan.
- Telegram sintetik WebApp bilan autentifikatsiya, Stars narxi, karta yashirinligi va yopiq Stars holati tekshirildi. Invoice yaratilmagan.
- Python 23 testdan 22 tasi o‘tdi. Asl nusxada 20 tadan 19 tasi o‘tdi. Ikkalasida ham test_presence_multitab_old_updates_and_expiry 60 soniyani kutadi, presence.py TTL 270 soniya. Bu vazifada presence o‘zgartirilmadi. Yangi testlar maxfiy maydonlarni chiqarib tashlash, ball qoidalari, ikki namuna belgisi, QR tasviri va havola, qayta ochish hamda PNG formatini tekshiradi.
- Haqiqiy qurilma, iOS Safari, Android Chrome, admin roli, jonli Telegram, haqiqiy hisob, to‘lov, ombor va masofaviy PDF tekshirilmadi. To‘liq WCAG audit o‘tkazilmadi.

## Bir martalik laboratoriya kuzatuvi

Chromium, mahalliy fixture, web-vitals, bir xil mehmon ssenariysi. Qiymatlar eski → yangi. Bu real tashriflar statistikasi emas.

| Kenglik | LCP ms | CLS | INP ms |
|---|---|---|---|
|390|152 → 132|0.00498 → 0|88 → 48|
|1440|64 → 116|0 → 0|192 → 112|

Desktop LCP ushbu urinishda 52 ms ko‘proq bo‘ldi. Barqaror xulosa uchun bir necha real qurilma o‘lchovi kerak.

## Takrorlash

Python requirements.txt va Playwright Chromium kerak. CHROME_BIN o‘zgaruvchisi mahalliy Chromium yo‘lini belgilaydi. Testlar uchun ishlab turgan server kerak emas.

    python -m unittest discover -s tests
    python review.py after
    python telegram_review.py
    python lab.py ../original ../node_modules/web-vitals/dist/web-vitals.iife.js

Oxirgi buyruqda original — asosiy commitning alohida nusxasi. Skrinshotlar ../after papkasiga tushadi.

Preview dastlab mehmonning GET /api/account?op=me so‘roviga 503 qaytardi. Cookie yo‘q bo‘lganda Accounts.current ham hech qanday hisob topmaydi. Shuning uchun faqat shu ochiq holatda omborni yaratishdan oldin account=null javobi beriladi. Test foydalanuvchi sessiyasi bilan so‘rov, login va wallet ombor orqali ishlashini tekshiradi. Preview hisob xizmatidagi saqlash konfiguratsiyasi o‘zgartirilmadi.
