"""Verified Telegram custom (premium) emoji ids for the emoji registry.

Every id was resolved with ``getStickerSet``; every animation frame was checked by eye
on 2026-12-10 (rotating emoji that turn edge-on and become unreadable are avoided).
Sources (public custom emoji sets):

* ``RestrictedEmoji`` (t.me/addemoji/RestrictedEmoji): animated, colourful; text and actions
* ``tgiosicons`` (t.me/addemoji/tgiosicons): animated iOS-style line icons; they are
  *adaptive* (``needs_repainting``), so they take the text colour in any theme
* ``FinanceEmoji``, ``NeuroIcons`` (adaptive arrows, warning sign)
* brand logos: ``AppIconsPack``, ``SocialEmoji``, ``AiIcons``, ``AppEmoji``,
  ``AutodeskEmoji``, ``ProductEmoji``

Midjourney has no custom emoji on purpose: the only logo found is a white, non-adaptive
outline that disappears on light chat themes.
Ids are defaults only: admins can change any of them in the admin panel.
Re-verify with ``pro-service emoji-check``.
"""

from __future__ import annotations

PACK_IDS: dict[str, str] = {
    "misc.wave": "5472055112702629499",
    "menu.subscriptions": "5373052667671093676",
    "menu.history": "5444856076954520455",
    "menu.profile": "5373012449597335010",
    "menu.expiry": "5451646226975955576",
    "menu.reviews": "5435957248314579621",
    "menu.contest": "5409008750893734809",
    "menu.rating": "5431577498364158238",
    "menu.support": "5465300082628763143",
    "menu.language": "5776233299424843260",
    "menu.webapp": "5472164874886846699",
    "nav.back": "5960671702059848143",
    "nav.home": "5938537205847822613",
    "nav.next": "5316967910978126649",
    "nav.prev": "5316554949872620408",
    "nav.refresh": "5264727218734524899",
    "nav.search": "5188311512791393083",
    "shop.all": "5431736674147114227",
    "shop.mine": "5445221832074483553",
    "shop.buy": "5431499171045581032",
    "shop.price": "5375296873982604963",
    "shop.duration": "5890937706803894250",
    "shop.stock": "5884479287171485878",
    "shop.sold": "5420315771991497307",
    "shop.discount": "5886285355279193209",
    "shop.autorenew": "6030657343744644592",
    "shop.promo": "5935831909027290613",
    "pay.timer": "5382194935057372936",
    "pay.test": "5411512278740640309",
    "status.ok": "5427009714745517609",
    "status.fail": "5465665476971471368",
    "status.wait": "5451646226975955576",
    "status.warn": "5260311318044378614",
    "status.gift": "5199749070830197566",
    "misc.star": "5435957248314579621",
    "misc.channel": "5469903029144657419",
    "misc.phone": "6039605143601680423",
    "misc.calendar": "5890937706803894250",
    "misc.money": "5472030678633684592",
    "misc.users": "5372926953978341366",
    "misc.link": "5375129357373165375",
    "medal.1": "5280735858926822987",
    "medal.2": "5283195573812340110",
    "medal.3": "5282750778409233531",
    "admin.panel": "6032742198179532882",
    "misc.diamond": "5471952986970267163",
    "misc.rocket": "5445284980978621387",
    "misc.party": "5436040291507247633",
    "misc.crown": "5467406098367521267",
    "misc.lightning": "5431449001532594346",
    "misc.thumbs": "5469770542288478598",
    "cat.design": "5431456208487716895",
    "cat.video": "5375464961822695044",
    "cat.movies": "5371081166013078244",
    "cat.ai": "5372981976804366741",
    "cat.education": "5938195768832692153",
    "cat.security": "6030445631921721471",
    "brand.canva": "6066352185581508349",
    "brand.figma": "5273824161330896702",
    "brand.adobe": "5246902052189122180",
    "brand.autodesk": "5278535517116318208",
    "brand.capcut": "6066728648054938321",
    "brand.prime": "6066739608811477443",
    "brand.chatgpt": "6068753458847028791",
    "brand.gemini": "5307682865994032614",
    "brand.claude": "5305774341441478933",
    "brand.perplexity": "5307856391262725310",
    "brand.duolingo": "6066492944544703888",
    "brand.expressvpn": "5177158577940333645",
    "brand.icloud": "5393325372869717520",
}


# Defaults replaced after the first release, as ``key: (old id, old fallback)``. The seeder
# moves database rows that still hold exactly these values to the new defaults; rows an
# admin changed are left alone.
SUPERSEDED: dict[str, tuple[str, str]] = {
    "nav.home": ("5465226866321268133", ""),
    "misc.phone": ("5407025283456835913", "📱"),
    "menu.history": ("5431736674147114227", ""),
    "shop.mine": ("5884479287171485878", "📦"),
    "pay.timer": ("5451732530048802485", ""),
    "misc.money": ("5375296873982604963", "💵"),
    "status.warn": ("6032636795387121097", ""),
    "nav.next": ("6037622221625626773", ""),
    "nav.prev": ("6039539366177541657", ""),
    "menu.expiry": ("5451732530048802485", ""),
    "status.wait": ("5451732530048802485", ""),
    "shop.promo": ("5377599075237502153", ""),
}
