# HoyoCheck

Feeds the HoyoCheck tab in Pocket Hub.

- **Daily check-in** for Genshin, Star Rail, ZZZ and HI3 at 13:30 Brazil time, after the Google script.
  "Already checked in" = the Google script did it; "Checked in by GitHub" = it hadn't. A second try at 20:30 for anything that failed.
- **Codes**: new Genshin, Star Rail and ZZZ codes are redeemed automatically (checked every 3 hours).
  New HI3 codes are listed so you can copy them into the game.
- **Events**: `events.json`, kept up to date by Claude. Each event's picture is fetched into `pictures/` automatically.

Results: `status/checkin.json` and `status/codes.json`. They only say what worked;
no UIDs, names or logins are written anywhere.

## Secrets (Settings → Secrets and variables → Actions)

| Name | What | Needed for |
|---|---|---|
| `HOYOLAB_COOKIE` | the login from your old Google script (`ltoken_v2=…; ltuid_v2=…`) | check-in |
| `HOYOVERSE_COOKIE` | `cookie_token_v2=…; account_mid_v2=…; account_id_v2=…` (Pocket Hub's "Refresh login" will fill this in) | redeeming codes |

Secrets can't be seen by anyone viewing this repo, and GitHub hides them in the run logs.

## Run it by hand

Actions → HoyoCheck → Run workflow.
