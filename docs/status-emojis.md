# Status replies and emojis

`ctx.answer` renders an inline status, for example
`<emoji> **Éxito** · Se activaron los mensajes de bienvenida.`.
Labels follow the guild language (Spanish or English). The optional hint remains
Discord subtext. Existing `view`, `ephemeral`, `deleteAfter`, `emoji=False` and
explicit `bold` arguments continue to work. The message is no longer bold by
default. Use `ctx.format_answer` when editing a previously sent status.

## Publish the icons

1. Deploy the changes and restart the bot.
2. As the bot owner, run `/status-emojis-sync` once. The prefix command also works.
3. Check the created, existing and failed counts. If any failed, retry after
   checking the bot's logs and Discord application emoji availability.

The command uploads the bundled PNGs as **application emojis**. No Imgur links
or guild emoji slots are needed. The text manifest
`bhawk/kernel/status_emojis.txt` contains PNGs encoded as base64. It ships with
the package. The names are `hawk_success`, `hawk_info`, `hawk_error`,
`hawk_warning`, `hawk_loading`, `hawk_question`, `hawk_neutral` and
`hawk_cancelled`. The first three are used by `ctx.answer`; the others are
available in `bot.status_emojis.get(kind)` for future features.

The command creates missing names and leaves existing emojis untouched. To
replace artwork, update the manifest and remove the corresponding application
emoji in Discord before syncing again. Existing messages containing the old
emoji ID will still refer to that old emoji.

On startup the bot loads application emoji IDs by name. Until an icon is
available, replies use a Unicode fallback. In a multi-process deployment run
the sync once and restart the other processes to refresh their caches.

## Change the artwork

Edit the JSON object in the text manifest, keeping its eight keys and replacing
each value with a base64-encoded PNG (up to 256 KiB). The application uploads
the image bytes directly. No external image host is required.
