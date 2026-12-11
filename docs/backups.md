# Database backups and restore

Part of the Minor module "Health check and status page, with automated backups and disaster recovery". The database (users, matches, ships, shots) is copied automatically every day, and any copy can be put back with one command.

## In short

| What | How |
|---|---|
| Automatic backup | The `db-backup` container makes one when it starts and then **every day** |
| Where | `backups/postgres/` in the project folder, on this computer (outside Docker) |
| How many | The **last 7**; older ones are deleted |
| Backup now | `make backup` |
| See the backups | `make show-backups` |
| Restore | `make restore` (latest) or `make restore f=<file>` |

```
db (PostgreSQL) <--- pg_dump --- db-backup container ---> backups/postgres/battleship-<date>.dump
       ^                                                             |
       +------------------- make restore (pg_restore + psql) --------+
```

## How it works

**Backup** ([infra/backups/backup.sh](../infra/backups/backup.sh))

1. `pg_dump` in *custom* format: compressed, and readable only by `pg_restore`.
2. The file is written as `.part` and checked with `pg_restore --list`. Only a readable backup gets its final name, so a backup cut in half never looks like a good one.
3. Rotation: only the newest `BACKUP_KEEP` (7) files are kept.

The `db-backup` container ([infra/backups/run-backup-schedule.sh](../infra/backups/run-backup-schedule.sh)) runs this at start and then every `BACKUP_INTERVAL_SECONDS` (86400 = 24 h). If a backup fails, it says so in `make logs s=db-backup` and tries again at the next turn; the game is never affected.

It uses the same image as the database (`postgres:16.8`), so `pg_dump` has the same version as the server.

**Why outside Docker:** the backups are in a folder of the project (`./backups/postgres`, ignored by git), not in a Docker volume. If the database volume is lost or deleted (`make fclean`), the backups are still there.

**Restore** ([infra/backups/restore.sh](../infra/backups/restore.sh)), what `make restore` does:

1. Asks for confirmation (type `yes`).
2. Stops the backend, so nobody writes during the restore.
3. Checks the backup file can be read.
4. **Saves the current database first** as `battleship-pre-restore-<date>.dump`, so the restore can be undone.
5. Empties the database and loads the backup **in one transaction**: the result is exactly the backup, or, if anything fails, exactly the database as it was.
6. Prints how many users and matches the restored database has, and starts the backend again.

## Settings (optional, `.env`)

| Variable | Default | Meaning |
|---|---|---|
| `BACKUP_INTERVAL_SECONDS` | `86400` | Seconds between automatic backups |
| `BACKUP_KEEP` | `7` | How many backups to keep |

## How to verify (evaluation)

1. The automatic backup exists right after `make up`:

   ```bash
   make show-backups
   ```

   One `battleship-<date>.dump` file is listed. `make logs s=db-backup` shows `backup: saved ...`.

   The date in the file name is in UTC (the same for every computer), so it can differ by one or two hours from the local time `make show-backups` shows.

2. **Disaster recovery demo:**
   1. Sign in and play a match (or create an account). Then `make backup`.
   2. Create another account, so the database changes after the backup.
   3. `make restore` and type `yes`. It ends with `done: N users, M matches`.
   4. Sign in with the account from step 2: it does not exist any more ("Invalid email or password"). The account from step 1 and its match are there.

      ![The account created after the backup is gone](.img/backups_doc/after_restore_account_gone.png)
   5. Undo the restore: `make restore f=battleship-pre-restore-<date>.dump` (the name is in `make show-backups`). The account from step 2 is back.

      ![make restore of the pre-restore copy: one more user](.img/backups_doc/make_restore.png)

      ![The account is back after undoing the restore](.img/backups_doc/account_back.png)

3. **Losing the whole database:**

   ```bash
   make fclean        # deletes every Docker volume, including the database
   make up            # empty database
   make restore f=battleship-<date>.dump
   ```

   The users and matches are back.

## Files

| File | What it does |
|---|---|
| [infra/backups/backup.sh](../infra/backups/backup.sh) | One backup: dump, check, rotation |
| [infra/backups/restore.sh](../infra/backups/restore.sh) | Restore: check, save the current database, replace it in one transaction |
| [infra/backups/run-backup-schedule.sh](../infra/backups/run-backup-schedule.sh) | Entrypoint of `db-backup`: a backup at start and every day |
| [compose.yml](../compose.yml) | The `db-backup` service |
| [Makefile](../Makefile) | `make backup`, `make show-backups`, `make restore` |
