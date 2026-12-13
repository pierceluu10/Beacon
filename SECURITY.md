# Security

Beacon acts with people's real accounts, so security problems come before everything else.

## Reporting a problem

Please don't open a public issue. Report it privately instead:
[open a security advisory](https://github.com/pierceluu10/Beacon/security/advisories/new). Only the maintainer can
see it.

Say what you did, what happened and what you expected. A request you sent or a page that triggers it helps a lot.

## What counts

- Making Beacon act without the spoken yes it should ask for.
- Getting it to type into a password, card or verification-code field, or to send one to the API.
- Getting it to open a blocked site, a local address or a private network.
- Using Beacon's server for more than one Mac's free share, or for anything other than Beacon.
- Leaking a key, a device id or anything from the memory folder.

The rules these protect are described in the [README](README.md#security).

## What to expect

Fixes to the server are deployed as soon as they're ready. Fixes to the app ship in the next release.
