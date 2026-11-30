# HoyoCheck

Feeds the HoyoCheck tab in Pocket Hub.

- **Daily check-in** for Genshin, Star Rail, ZZZ and HI3 (13:05 Brazil time).
- **Codes**: new Genshin, Star Rail and ZZZ codes are redeemed automatically (checked every 3 hours).
  New HI3 codes are listed so you can copy them into the game.
- **Events** (coming): the event list the app downloads.

Results: `status/checkin.json` and `status/codes.json`. They only say what worked;
no UIDs, names or logins are written anywhere.

## Secrets (Settings → Secrets and variables → Actions)

| Name | What | Needed for |
|---|---|---|
| `HOYOLAB_COOKIE` | the login from your old Google script (`ltoken_v2=…; ltuid_v2=…`) | check-in |
| `HOYOVERSE_COOKIE` | `cookie_token_v2=…; account_mid_v2=…; account_id_v2=…` (Pocket Hub's "Refresh login" will fill this in) | redeeming codes |
| `DISCORD_WEBHOOK` | optional: your Discord alert link | Discord messages |

Secrets can't be seen by anyone viewing this repo, and GitHub hides them in the run logs.

## Run it by hand

Actions → HoyoCheck → Run workflow.
