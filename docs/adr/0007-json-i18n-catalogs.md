# 0007. JSON i18n catalogs

- Status: Accepted
- Date: 2026-12-10

## Context
All user-facing text must exist in Uzbek (Latin, default), Russian and English. Admin
content (product names, descriptions) must also be multilingual.

## Decision
* Static texts: nested JSON catalogs in `backend/locales/<lang>/*.json`, dotted keys,
  `str.format` placeholders. Missing keys fall back to `uz`, then to the key itself.
* The Mini App has its own i18next catalogs in `webapp/src/locales/`.
* Error codes (`errors.<code>`) are shared: the API returns the code and a localised
  message, the bot renders the same key.
* Admin content is stored as JSONB `{"uz", "ru", "en"}` and resolved with `pick()`.
* A unit test enforces that every language has the same keys and placeholders.

## Consequences
No gettext toolchain and no compilation step. Translators can edit plain JSON.
