"""Realistic demo catalog matching the reference bot (prices in whole so'm)."""

from __future__ import annotations

from dataclasses import dataclass, field

I18n = dict[str, str]


def t(uz: str, ru: str, en: str) -> I18n:
    return {"uz": uz, "ru": ru, "en": en}


@dataclass(frozen=True)
class CategorySeed:
    slug: str
    emoji: str
    name: I18n


@dataclass(frozen=True)
class ServiceSeed:
    key: str
    emoji: str
    about: I18n
    features: I18n


@dataclass(frozen=True)
class ProductSeed:
    slug: str
    category: str
    service: str
    name: I18n
    days: int
    price: int
    old_price: int | None = None
    popular: bool = False
    tags: list[str] = field(default_factory=list)
    stock: int = 12


CATEGORIES = [
    CategorySeed("design", "🎨", t("Dizayn", "Дизайн", "Design")),
    CategorySeed("video", "🎬", t("Video montaj", "Видеомонтаж", "Video editing")),
    CategorySeed("movies", "🍿", t("Kino", "Кино", "Movies")),
    CategorySeed("ai", "🤖", t("Sun'iy intellekt", "Искусственный интеллект", "AI")),
    CategorySeed("education", "🎓", t("Ta'lim", "Образование", "Education")),
    CategorySeed("security", "🛡", t("Xavfsizlik", "Безопасность", "Security")),
]

SERVICES: dict[str, ServiceSeed] = {
    s.key: s
    for s in [
        ServiceSeed(
            "canva",
            "🎨",
            t(
                "Canva — dizayn yaratish uchun eng qulay onlayn platforma.",
                "Canva — самая удобная онлайн-платформа для дизайна.",
                "Canva — the easiest online design platform.",
            ),
            t(
                "Premium shablonlar, Brand Kit, fonni olib tashlash, Magic Studio AI vositalari.",
                "Премиум-шаблоны, Brand Kit, удаление фона, AI-инструменты Magic Studio.",
                "Premium templates, Brand Kit, background remover, Magic Studio AI tools.",
            ),
        ),
        ServiceSeed(
            "figma",
            "🖌",
            t(
                "Figma — interfeys dizayni va prototiplash uchun professional vosita.",
                "Figma — профессиональный инструмент для UI-дизайна и прототипов.",
                "Figma — the professional tool for UI design and prototyping.",
            ),
            t(
                "Cheksiz loyihalar, Dev Mode, kutubxonalar, jamoaviy ishlash.",
                "Безлимитные проекты, Dev Mode, библиотеки, командная работа.",
                "Unlimited projects, Dev Mode, libraries, team collaboration.",
            ),
        ),
        ServiceSeed(
            "adobe",
            "🅰️",
            t(
                "Adobe Creative Cloud — Photoshop, Illustrator, Premiere Pro va 20+ ilova.",
                "Adobe Creative Cloud — Photoshop, Illustrator, Premiere Pro и 20+ приложений.",
                "Adobe Creative Cloud — Photoshop, Illustrator, Premiere Pro and 20+ apps.",
            ),
            t(
                "Barcha ilovalar, 100 GB bulut, Adobe Fonts, Firefly generativ AI.",
                "Все приложения, 100 ГБ облака, Adobe Fonts, генеративный AI Firefly.",
                "All apps, 100 GB cloud, Adobe Fonts, Firefly generative AI.",
            ),
        ),
        ServiceSeed(
            "autodesk",
            "📐",
            t(
                "Autodesk — AutoCAD, 3ds Max, Revit va boshqa muhandislik dasturlari.",
                "Autodesk — AutoCAD, 3ds Max, Revit и другие инженерные программы.",
                "Autodesk — AutoCAD, 3ds Max, Revit and other engineering software.",
            ),
            t(
                "Ta'lim litsenziyasi, barcha asosiy dasturlar, rasmiy yangilanishlar.",
                "Образовательная лицензия, все основные программы, официальные обновления.",
                "Education license, all core apps, official updates.",
            ),
        ),
        ServiceSeed(
            "capcut",
            "✂️",
            t(
                "CapCut Pro — telefon va kompyuter uchun kuchli video muharrir.",
                "CapCut Pro — мощный видеоредактор для телефона и компьютера.",
                "CapCut Pro — a powerful video editor for phone and desktop.",
            ),
            t(
                "Suv belgisiz eksport, Pro effektlar, AI vositalari, 100 GB bulut.",
                "Экспорт без водяного знака, Pro-эффекты, AI-инструменты, 100 ГБ облака.",
                "Watermark-free export, Pro effects, AI tools, 100 GB cloud.",
            ),
        ),
        ServiceSeed(
            "prime",
            "🎞",
            t(
                "Amazon Prime Video — minglab film va seriallar, Prime Originals.",
                "Amazon Prime Video — тысячи фильмов и сериалов, Prime Originals.",
                "Amazon Prime Video — thousands of movies and series, Prime Originals.",
            ),
            t(
                "4K UHD, yuklab olib ko'rish, bir nechta qurilma.",
                "4K UHD, просмотр офлайн, несколько устройств.",
                "4K UHD, offline downloads, multiple devices.",
            ),
        ),
        ServiceSeed(
            "chatgpt",
            "💬",
            t(
                "ChatGPT — OpenAI'ning eng kuchli modellariga kengaytirilgan kirish.",
                "ChatGPT — расширенный доступ к самым мощным моделям OpenAI.",
                "ChatGPT — extended access to OpenAI's most capable models.",
            ),
            t(
                "Eng yangi modellar, tasvir yaratish, Deep Research, ovozli rejim.",
                "Новейшие модели, генерация изображений, Deep Research, голосовой режим.",
                "Latest models, image generation, Deep Research, voice mode.",
            ),
        ),
        ServiceSeed(
            "gemini",
            "✨",
            t(
                "Google Gemini — Google'ning ilg'or AI modellari va 2 TB+ xotira.",
                "Google Gemini — продвинутые AI-модели Google и от 2 ТБ хранилища.",
                "Google Gemini — Google's advanced AI models plus 2 TB+ storage.",
            ),
            t(
                "Gemini Pro modellari, Veo video, NotebookLM, Gmail va Docs'da AI.",
                "Модели Gemini Pro, видео Veo, NotebookLM, AI в Gmail и Docs.",
                "Gemini Pro models, Veo video, NotebookLM, AI in Gmail and Docs.",
            ),
        ),
        ServiceSeed(
            "claude",
            "🧠",
            t(
                "Claude — Anthropic'ning yozish, tahlil va kod uchun AI yordamchisi.",
                "Claude — AI-ассистент Anthropic для текстов, анализа и кода.",
                "Claude — Anthropic's AI assistant for writing, analysis and code.",
            ),
            t(
                "Yuqori limitlar, Projects, Claude Code, eng yangi modellar.",
                "Повышенные лимиты, Projects, Claude Code, новейшие модели.",
                "Higher limits, Projects, Claude Code, latest models.",
            ),
        ),
        ServiceSeed(
            "perplexity",
            "🔍",
            t(
                "Perplexity Pro — manbalar bilan javob beruvchi AI qidiruv.",
                "Perplexity Pro — AI-поиск с ответами и источниками.",
                "Perplexity Pro — AI search with cited answers.",
            ),
            t(
                "Pro qidiruvlar, ilg'or modellar, fayl tahlili.",
                "Pro-поиски, продвинутые модели, анализ файлов.",
                "Pro searches, advanced models, file analysis.",
            ),
        ),
        ServiceSeed(
            "midjourney",
            "🖼",
            t(
                "Midjourney — matndan yuqori sifatli rasmlar yaratish.",
                "Midjourney — генерация качественных изображений из текста.",
                "Midjourney — high-quality images from text prompts.",
            ),
            t(
                "Tezkor GPU vaqti, tijoriy foydalanish huquqi.",
                "Быстрые GPU-минуты, коммерческое использование.",
                "Fast GPU time, commercial usage rights.",
            ),
        ),
        ServiceSeed(
            "duolingo",
            "🦉",
            t(
                "Duolingo Super Family — reklamasiz va cheksiz yuraklar bilan til o'rganish.",
                "Duolingo Super Family — изучение языков без рекламы и с бесконечными жизнями.",
                "Duolingo Super Family — learn languages ad-free with unlimited hearts.",
            ),
            t(
                "6 kishigacha, reklamasiz, cheksiz yuraklar, shaxsiy mashqlar.",
                "До 6 человек, без рекламы, бесконечные жизни, персональная практика.",
                "Up to 6 members, no ads, unlimited hearts, personalised practice.",
            ),
        ),
        ServiceSeed(
            "expressvpn",
            "🛡",
            t(
                "ExpressVPN — tezkor va xavfsiz VPN, 100+ davlatda serverlar.",
                "ExpressVPN — быстрый и безопасный VPN, серверы в 100+ странах.",
                "ExpressVPN — fast, secure VPN with servers in 100+ countries.",
            ),
            t(
                "8 ta qurilma, loglarsiz siyosat, yuqori tezlik.",
                "8 устройств, политика no-logs, высокая скорость.",
                "8 devices, no-logs policy, high speed.",
            ),
        ),
        ServiceSeed(
            "icloud",
            "☁️",
            t(
                "iCloud+ 2 TB Family — butun oila uchun Apple bulut xotirasi.",
                "iCloud+ 2 ТБ Family — облачное хранилище Apple для всей семьи.",
                "iCloud+ 2 TB Family — Apple cloud storage for the whole family.",
            ),
            t(
                "2 TB xotira, Private Relay, Hide My Email, 5 kishigacha.",
                "2 ТБ хранилища, Private Relay, Hide My Email, до 5 человек.",
                "2 TB storage, Private Relay, Hide My Email, up to 5 people.",
            ),
        ),
    ]
}


def _p(
    slug: str,
    category: str,
    service: str,
    uz: str,
    ru: str,
    en: str,
    days: int,
    price: int,
    **kw: object,
) -> ProductSeed:
    return ProductSeed(slug, category, service, t(uz, ru, en), days, price, **kw)  # type: ignore[arg-type]


M1, M3, M6, Y1 = 30, 90, 180, 365

PRODUCTS = [
    # Design (6)
    _p(
        "canva-edu-pro-1y",
        "design",
        "canva",
        "Canva Edu Pro",
        "Canva Edu Pro",
        "Canva Edu Pro",
        Y1,
        100_000,
        old_price=150_000,
        popular=True,
        tags=["hit"],
    ),
    _p(
        "canva-business-1m",
        "design",
        "canva",
        "Canva Biznes Pro",
        "Canva Бизнес Pro",
        "Canva Business Pro",
        M1,
        50_000,
    ),
    _p(
        "canva-business-1y",
        "design",
        "canva",
        "Canva Biznes Pro",
        "Canva Бизнес Pro",
        "Canva Business Pro",
        Y1,
        450_000,
        old_price=600_000,
    ),
    _p(
        "figma-pro-edu-1m",
        "design",
        "figma",
        "Figma Pro Education",
        "Figma Pro Education",
        "Figma Pro Education",
        M1,
        90_000,
        tags=["new"],
    ),
    _p(
        "adobe-cc-1m",
        "design",
        "adobe",
        "Adobe Creative Cloud",
        "Adobe Creative Cloud",
        "Adobe Creative Cloud",
        M1,
        290_000,
        popular=True,
        stock=2,
    ),
    _p(
        "autodesk-edu-1y",
        "design",
        "autodesk",
        "Autodesk Education",
        "Autodesk Education",
        "Autodesk Education",
        Y1,
        350_000,
    ),
    # Video editing (3)
    _p(
        "capcut-pro-1m",
        "video",
        "capcut",
        "CapCut Pro",
        "CapCut Pro",
        "CapCut Pro",
        M1,
        75_000,
        popular=True,
    ),
    _p(
        "capcut-pro-6m",
        "video",
        "capcut",
        "CapCut Pro",
        "CapCut Pro",
        "CapCut Pro",
        M6,
        430_000,
        old_price=450_000,
    ),
    _p(
        "capcut-pro-1y",
        "video",
        "capcut",
        "CapCut Pro",
        "CapCut Pro",
        "CapCut Pro",
        Y1,
        700_000,
        old_price=900_000,
        tags=["best"],
    ),
    # Movies (2)
    _p(
        "prime-video-1m", "movies", "prime", "Prime Video", "Prime Video", "Prime Video", M1, 60_000
    ),
    _p(
        "prime-video-6m",
        "movies",
        "prime",
        "Prime Video",
        "Prime Video",
        "Prime Video",
        M6,
        300_000,
        old_price=360_000,
    ),
    # AI (12)
    _p(
        "chatgpt-plus-personal-1m",
        "ai",
        "chatgpt",
        "ChatGPT Plus shaxsiy",
        "ChatGPT Plus личный",
        "ChatGPT Plus personal",
        M1,
        220_000,
        popular=True,
        tags=["hit"],
    ),
    _p(
        "chatgpt-plus-team-1m",
        "ai",
        "chatgpt",
        "ChatGPT Plus jamoa",
        "ChatGPT Plus командный",
        "ChatGPT Plus team",
        M1,
        75_000,
        popular=True,
    ),
    _p(
        "chatgpt-pro-1m",
        "ai",
        "chatgpt",
        "ChatGPT Pro",
        "ChatGPT Pro",
        "ChatGPT Pro",
        M1,
        2_490_000,
        stock=3,
    ),
    _p(
        "gemini-pro-1m",
        "ai",
        "gemini",
        "Gemini AI Pro",
        "Gemini AI Pro",
        "Gemini AI Pro",
        M1,
        69_000,
        tags=["new"],
    ),
    _p(
        "gemini-pro-1y",
        "ai",
        "gemini",
        "Gemini AI Pro",
        "Gemini AI Pro",
        "Gemini AI Pro",
        Y1,
        590_000,
        old_price=828_000,
    ),
    _p(
        "gemini-ultra-1m",
        "ai",
        "gemini",
        "Gemini Ultra",
        "Gemini Ultra",
        "Gemini Ultra",
        M1,
        1_290_000,
        tags=["premium"],
        stock=4,
    ),
    _p(
        "claude-pro-1m",
        "ai",
        "claude",
        "Claude Pro",
        "Claude Pro",
        "Claude Pro",
        M1,
        260_000,
        popular=True,
        tags=["new"],
    ),
    _p(
        "claude-pro-3m",
        "ai",
        "claude",
        "Claude Pro",
        "Claude Pro",
        "Claude Pro",
        M3,
        750_000,
        old_price=780_000,
    ),
    _p(
        "claude-max-5x-1m",
        "ai",
        "claude",
        "Claude Max 5x",
        "Claude Max 5x",
        "Claude Max 5x",
        M1,
        1_290_000,
        tags=["premium"],
    ),
    _p(
        "claude-max-20x-1m",
        "ai",
        "claude",
        "Claude Max 20x",
        "Claude Max 20x",
        "Claude Max 20x",
        M1,
        2_490_000,
        tags=["premium"],
        stock=2,
    ),
    _p(
        "perplexity-pro-1y",
        "ai",
        "perplexity",
        "Perplexity Pro",
        "Perplexity Pro",
        "Perplexity Pro",
        Y1,
        150_000,
        old_price=250_000,
    ),
    _p(
        "midjourney-basic-1m",
        "ai",
        "midjourney",
        "Midjourney Basic",
        "Midjourney Basic",
        "Midjourney Basic",
        M1,
        130_000,
    ),
    # Education (3)
    _p(
        "duolingo-family-3m",
        "education",
        "duolingo",
        "Duolingo Super Family",
        "Duolingo Super Family",
        "Duolingo Super Family",
        M3,
        120_000,
    ),
    _p(
        "duolingo-family-6m",
        "education",
        "duolingo",
        "Duolingo Super Family",
        "Duolingo Super Family",
        "Duolingo Super Family",
        M6,
        210_000,
    ),
    _p(
        "duolingo-family-1y",
        "education",
        "duolingo",
        "Duolingo Super Family",
        "Duolingo Super Family",
        "Duolingo Super Family",
        Y1,
        360_000,
        old_price=420_000,
    ),
    # Security (5)
    _p(
        "expressvpn-1m",
        "security",
        "expressvpn",
        "ExpressVPN",
        "ExpressVPN",
        "ExpressVPN",
        M1,
        75_000,
    ),
    _p(
        "icloud-2tb-family-1m",
        "security",
        "icloud",
        "iCloud+ 2 TB Family",
        "iCloud+ 2 ТБ Family",
        "iCloud+ 2 TB Family",
        M1,
        89_000,
    ),
    _p(
        "icloud-2tb-family-3m",
        "security",
        "icloud",
        "iCloud+ 2 TB Family",
        "iCloud+ 2 ТБ Family",
        "iCloud+ 2 TB Family",
        M3,
        259_000,
    ),
    _p(
        "icloud-2tb-family-6m",
        "security",
        "icloud",
        "iCloud+ 2 TB Family",
        "iCloud+ 2 ТБ Family",
        "iCloud+ 2 TB Family",
        M6,
        399_000,
    ),
    _p(
        "icloud-2tb-family-1y",
        "security",
        "icloud",
        "iCloud+ 2 TB Family",
        "iCloud+ 2 ТБ Family",
        "iCloud+ 2 TB Family",
        Y1,
        699_000,
        old_price=1_068_000,
        tags=["best"],
    ),
]

BANNERS = [
    {
        "title": t("Canva Edu Pro — 1 yil", "Canva Edu Pro — 1 год", "Canva Edu Pro — 1 year"),
        "subtitle": t("Atigi 100 000 so'm", "Всего 100 000 сум", "Only 100,000 so'm"),
        "gradient": "from-sky-500 to-violet-600",
        "product": "canva-edu-pro-1y",
    },
    {
        "title": t("Claude Pro endi bizda", "Claude Pro теперь у нас", "Claude Pro is here"),
        "subtitle": t(
            "Kod, tahlil va matnlar uchun",
            "Для кода, анализа и текстов",
            "For code, analysis and writing",
        ),
        "gradient": "from-orange-500 to-rose-500",
        "product": "claude-pro-1m",
    },
    {
        "title": t("Do'stlarni taklif qiling", "Приглашайте друзей", "Invite friends"),
        "subtitle": t(
            "Har bir xarid uchun 100 ball",
            "100 баллов за каждую покупку",
            "100 points for every purchase",
        ),
        "gradient": "from-emerald-500 to-teal-600",
        "link": "/contest",
    },
]
