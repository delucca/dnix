
**Writing.** `op-agent` may also create and edit items in @vault@. A secret never goes on a command line, where other processes and the transcript see it, and never into a file you leave behind. It travels in a pipe, inside the item's JSON on standard input, and these filters stop when the command printed nothing or the field does not exist.

- **Create** - only a title that `op-agent item list --vault @vault@` does not show: a second item of one title breaks every reference to the first.

  ```sh
  <command that prints the secret> \
    | jq -Rs 'rtrimstr("\n") | if . == "" then error("the command printed nothing") else {title: "<title>", category: "API_CREDENTIAL", fields: [{id: "credential", type: "CONCEALED", label: "credential", value: .}]} end' \
    | op-agent item create --vault @vault@ - > /dev/null
  ```

- **Edit** - send the item's own JSON back with one field changed. It changes the value for every machine that reads the item.

  ```sh
  op-agent item get "<item>" --vault @vault@ --format json \
    | jq --arg field "<field>" --rawfile value <(<command that prints the secret>) '($value | rtrimstr("\n")) as $v | if $v == "" then error("the command printed nothing") elif any(.fields[]; .label == $field) then (.fields[] | select(.label == $field)).value = $v else error("no field " + $field) end' \
    | op-agent item edit "<item>" --vault @vault@ > /dev/null
  ```

Never pass a secret as an assignment such as `'<field>=<value>'`, and keep the output of these commands out of the transcript, as shown. Then check the length with `op-agent read "op://@vault@/<item>/<field>" | wc -c`, and say in your last message which item and field you wrote, never the value. Deleting an item is the person's decision: ask first.
