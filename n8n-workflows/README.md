# n8n Workflows

These are sanitized n8n exports from an older workflow-based version of the comment moderation system. They are included for reference for teams that want to understand or adapt the workflow approach.

## Included workflows

- `get-comments-ads-meta-page.json` — collects recent comments for active ad creatives from Meta and appends/updates the `Comments` sheet.
- `get-comments-organic-facebook-page.json` — collects organic Facebook page post comments.
- `get-comments-organic-instagram-page.json` — collects organic Instagram media comments.
- `hide-comments-facebook-instagram.json` — reads rows from the `Comments` sheet and hides selected Facebook/Instagram comments.

## Google Sheet target

All Google Sheets nodes point to:

- Spreadsheet: https://docs.google.com/spreadsheets/d/1_kgBrzhjVUOLG_3iNwbueOSpyoZN6Icw3FEp1txCo48/edit?gid=2077159431#gid=2077159431
- Sheet tab: `Comments`

The expected columns are unchanged from the original workflow:

`created_time`, `message`, `comment_id`, `source`, `is_hidden`, `username`, `recommendation`, `previous status`, `status`, `_action`, `_modReason`, `_topScores`, `_flagged`, `final_status`.

## Sanitization notes

- Product-specific names were replaced with generic Meta/comment moderation names.
- Credential IDs were replaced with `__REPLACE_IN_N8N__`; reconnect credentials after import.
- Meta object IDs were replaced with `YOUR_FACEBOOK_PAGE_ID` and `YOUR_INSTAGRAM_BUSINESS_ACCOUNT_ID`; set them after import.
- The PostgreSQL ad-selection query has no hardcoded account id. Add your own source filter if needed.
- Workflows are inactive by default after import.

These workflows are examples, not the recommended production runtime. The Python/Postgres starter in this repository is the maintained baseline.
