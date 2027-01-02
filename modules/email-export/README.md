# email-export

Write mailboxes read over IMAP as [bilbo conversation files](https://github.com/delucca/bilbo/wiki/Conversation-files), one per thread, so `bilbo recall` finds what was written. For a NixOS machine. The export only reads the mailbox: it opens folders with `EXAMINE` and fetches with `BODY.PEEK`.

## Use

With [the dnix input available](../../README.md#use-a-module), add:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.nixosModules.emailExport ];
  dnix.emailExport = {
    enable = true;
    me = "Alice";
    group = "users";
    timeZone = "Europe/Lisbon";
    accounts.gmail = {
      host = "imap.gmail.com";
      user = "alice@example.com";
      passwordFile = "/run/secrets/email-gmail";
      folders = [ "\\All" ];
    };
    accounts.icloud = {
      host = "imap.mail.me.com";
      user = "alice@example.com";
      passwordFile = "/run/secrets/email-icloud";
      folders = [ "INBOX" "Archive" "\\Sent" ];
    };
  };
}
```

An account's name is the `source` of its files, `email-<name>`. Use an app password, kept in a file that you manage. A folder is given by its name as the server spells it, or by a special-use flag such as `\All` or `\Sent`. Gmail's `\All` holds everything but Spam and Trash. Mail in a folder that is not listed counts as not in the mailbox. [The option definitions](default.nix) also have `port` and `calendar`, every 15 minutes by default. A new `me` reaches the lines written or changed after it.

Each account has its own unit, `email-export-<name>`, run from a timer as the system user `email-export`, and its own folder, `/var/lib/email-export/<name>`. The folder belongs to `email-export` and to `group`, whose members read the mail. By default `group` is `email-export`, the unit's own, so set it to a group that the readers are in. The unit does not need to be in it.

A new `group` moves the folder, and the files already written stay in the old one, so run `chgrp <group> /var/lib/email-export/<name>/*.jsonl` after changing it. A new account name exports the whole mailbox again, to a new folder and a new `source`. Before you rename one, [turn the old name off](#turn-it-off).

Then, as a reader, make bilbo follow each folder:

```sh
bilbo remember /var/lib/email-export/gmail --kind conversation --follow
```

## What a run does

A run lists every folder, reads the header fields of the messages it has not seen, then reads the new ones, thread by thread, and rewrites only the files that differ. The first run reads the whole mailbox, which over a full history can take some tens of minutes. It saves what it has every 200 messages, so a stopped run goes on from its last batch.

- A thread is one file. A message joins the thread of the nearest message it references. The thread keeps its id when an older message turns up later. Its name is the subject of its first line that is not deleted.
- A message is one line, also when it stands in two folders. The line's id is the Message-ID. A different message that reuses an id gets one of its own.
- A line says `me` only when the message stands in the folder flagged `\Sent`, or has Gmail's `\Sent` label. Mail that only claims to be from one of the accounts says `unverified: <address>`.
- A quoted line goes when its words already stand earlier in the file. Other quoted text stays, so a forward and a quote of mail that was never in the mailbox are kept. A reply that quotes a message deleted before the reply was first read keeps that quote.
- A line is marked deleted when its message has stood in no listed folder for an hour, and gets its text back if the message returns. A message that `me` sent returns only from the Sent folder, and one that returns while another of its thread stays deleted loses its quoted text. No line is deleted for being missing after a listing that was refused, cut or short, or while a listed message has no name yet.
- A line is also marked deleted by rule, when its message is read again and is now left out. That needs no missing message.
- When more than 50 lines, and more than 5% of the live ones, are due for deletion at once, they wait 24 hours, and the run is not good meanwhile.

## What goes in

- The subject, the sender and the message's own words, from the plain-text part, or from the HTML part when there is no plain one or it is nearly empty.
- The names of attachments, not their contents.
- The first 4 MiB of each message.
- Links written in the text, except that one over 150 characters, or one that looks like it carries a token or tracks, is cut to its host.

These stay out:

- mail with a `List-Id` or `List-Unsubscribe` header, whose body is never read, unless the account sent it or got another copy outside the list;
- login mail: verification and access codes, password resets, sign-in links and address confirmations, as a whole message;
- drafts, recipients, and the targets of links in HTML;
- a message that takes more than 10 seconds to parse or cannot be parsed;
- a message the server would not give in 5 runs, or in 192, two days, while most of what is asked gets no answer, and one at which it ends the connection 5 times, whose headers are asked again once a day.

## Secrets

The password reaches the unit through `LoadCredential`, and the server, address and folders through its environment, never on a command line.

Text, subjects, sender names and attachment names pass the filter that [the WhatsApp export](../whatsapp-export/README.md#secrets) describes, with the same misses, and [the login rules](message.py) drop whole messages before that. Both are patterns, so they miss:

- a code or password with no word near it that names it, in Portuguese or English;
- spelled-out codes, other languages, and anything inside an image, a document or an attachment;
- a password that is a plain word after `é` or `is`;
- card numbers, CPF, Pix keys and account numbers, which stay in;
- addresses of senders.

They also leave out too much: a friend who writes an access code in an ordinary message has that message missing as a whole.

bilbo never takes text out of its store, so what got in once stays there. When the rules get better, raise `RULES` in [export.py](export.py): the next run reads every message again, rewrites the lines that differ and deletes the lines that are now left out, under the 24 hour rule above. Rehearse that on a copy first.

A line written again keeps its id, place, time and sender, and gains no quoted text. The exception is a line from `me` whose message is no longer in the Sent folder: it then says `unverified: <address>`.

## Freshness and recovery

A good run touches `.last-good-run` in the account's folder. Alert on its age; the module sends no alert itself. A run is not good, and the marker is left alone, when:

- the sign-in was refused, which the journal says as `sign-in refused`: make a new app password and put it in `passwordFile`;
- a listed folder is missing, or a listing was not whole;
- a message the run asked for got no answer and is not yet given up, or a file is broken, whose thread is skipped;
- the server ended the connection, which the journal says as `export failed`;
- a listed message's headers cannot be read, which the journal says as `deletions held`: no line is marked deleted for being missing, in the whole mailbox. An alert that stays is one message. Move it out of the listed folders or delete it; `.state.json` has its folder and uid under `failed`;
- many deletions wait: the alert can mean "many emails were deleted at once". If you meant it, wait a day. If not, restore the messages, and the deletions are dropped;
- at least 5 messages could not be read and they outnumber the ones that could.

The journal holds counts, error types and line numbers of the script, never text, names, subjects, ids, addresses or what the server said. Deletions by rule go on while the others are held.

The files are the truth, and `.state.json` only saves reading again.

- **The state is lost.** The next run reads every message again, bodies too, as after a new `RULES`, because deletions by rule may have been waiting. It takes as long as the first run, and also asks again for what had been given up.
- **The folder is lost.** The next run rebuilds it with the same thread ids. A thread whose first message is gone from the mailbox and is named by no reply gets a new id, and the old entry stays in bilbo.
- **A file is broken.** Delete it, and the next run writes it again from the mailbox.

## Turn it off

Removing a file does not remove it from bilbo. Disable the module, remove the follows, then take the entries out of `recall`, account by account, as the reader:

```sh
bilbo remember /var/lib/email-export/gmail --kind conversation --tag email-gone
bilbo tag tag:email-gone | cut -f1 | xargs bilbo forget
```

bilbo keeps what they held in its store, and `bilbo read <id>#g<n>` still prints it. The files stay until you delete them. A forgotten thread stays forgotten if the export is turned on again.

## What it cannot tell

- The name and address of a sender are what the message claims, so `Name <address>` can be forged. Only `me` is tied to the Sent folder.
- Recipients, and so whether a message was meant for you, are not in the file.
- A message moved to a folder that is not listed looks deleted.

## Checks

`nix build .#checks.aarch64-darwin.email-export` checks the module and runs the built command once. `email-export-message` tests the parsing and the login rules, and `email-export-run` the export against [a fake IMAP server](fake_imap.py), which fails on any command that could change a mailbox.
