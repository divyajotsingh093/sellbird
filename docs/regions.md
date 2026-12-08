# Teams and regions

One company, several sellers, each covering a territory. Every seller runs
Sellbird on their own computer with their own mailbox (that's what keeps
sending deliverable and replies private), but they should all describe the
product the same way, follow the same compliance rules and target the right
geography for their patch. A **region pack** does that without anyone editing YAML.

## For a seller: set up your region

You need Sellbird installed (see the README's Quick start) and your team's pack.

```bash
git clone <your team's private pack repo> pack     # inside your sellbird folder
sellbird region list                               # the regions in the pack
sellbird region use india                          # asks your name, mailbox, LinkedIn, booking link
```

That writes `sellbird.local.yaml` (the config Sellbird reads first) and the
pack's skills into `skills/`. Then connect your mailbox (`sellbird gmail auth`
or `sellbird microsoft auth`), check `sellbird warmup`, and open
`sellbird dashboard`. Every email waits in the Outbox for your approval.

When the pack changes, `git -C pack pull` and run `sellbird region use <code>`
again. Your old config is kept as a timestamped `.bak` file next to it.

| Command | What it does |
|---|---|
| `sellbird region list` | Regions in the pack, marking yours |
| `sellbird region use CODE` | Writes your config for that region (asks for what it needs) |
| `sellbird region use CODE --name "…" --email … --booking-url https://… --yes` | Same, without questions |
| `sellbird region use CODE --dry-run` | Prints the config instead of writing it |
| `sellbird region current` | Which region this Sellbird was set up for |
| `sellbird region check` | For whoever keeps the pack: builds every region and reports problems |

The pack is found at `--pack PATH`, else `$SELLBIRD_PACK`, else `pack/` in
the Sellbird folder (gitignored).

## For whoever keeps the pack

Start from [`examples/region-pack`](../examples/region-pack) and keep your copy in
a **private** repository: it holds your positioning, pricing and who you target.

```
pack.yaml                 # the company: persona.company, product, icp, channels, compliance, ...
regions/<code>.yaml       # one region: geography, time zone, office address, Precleared, ...
regions/<code>.md         # optional: what's different about selling there (language, rules)
skills/*.md               # optional: product_knowledge.md, competitive_intel.md, ...
```

- Both YAML files hold ordinary `sellbird.yaml` settings
  ([configuration](configuration.md)). A region's settings are laid over the
  company's: mappings merge key by key, and anything else (a list, a string)
  replaces. So a region that sets `icp.geography` replaces the list, and one that
  sets only `product.pricing` keeps the rest of `product`.
- `pack.yaml` may carry `pack: {name, version}` and a region file
  `region: {name, summary}`. Neither reaches the seller's config.
- Strings can name the seller: `{bd_name}`, `{bd_first_name}`, `{bd_email}`,
  `{bd_linkedin}`, `{booking_url}`, `{region_name}`, `{region_code}`. The seller's
  name, email, LinkedIn and booking link always win over the pack.
- A region's `.md` notes are appended to `skills/product_knowledge.md` under
  "Selling in <region>", so every agent reads them.
- The file name is the code sellers type: lowercase letters, digits, `-` and `_`.
- Run `sellbird region check` before you push: it builds every region for a
  sample seller and validates it exactly as Sellbird will.

Keep `channels.email.require_approval: true` in the pack. Let each seller turn
on autopilot themselves once they've approved a batch or two by hand.
