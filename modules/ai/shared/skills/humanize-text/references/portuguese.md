# Brazilian Portuguese

Read this when the text you edit is in Portuguese.

**Match the place.** Models write Portuguese too formally. In a chat, "a gente", "pra", "tá" and "dá pra" are normal. In a ticket, a pull request or a document, write "você", the active voice and everyday words, with neither slang nor ceremony. Do not cheer the reader up: "ótima notícia" and "seguimos avançando" say nothing.

**Write in direct order.** Keep subject, verb and object together, with no clause pushed in between. Prefer the verb to the noun: "validamos", not "realizamos a validação". Rewrite a chain such as "a análise da causa da falha do envio" with a verb: "analisamos por que o envio falhou".

**Undo what comes from English.**

- Drop "seu" and "sua" when the owner is obvious: "abra o arquivo".
- Drop a repeated subject pronoun.
- Use the present for what happens regularly: "o job roda às 8h".
- Write "poder", not "ser capaz de", and "vou enviar", not "vou estar enviando".
- Write months, weekdays and languages in lowercase, and numbers as 1.000,50.
- Do not end a sentence with a comment in the gerund, such as ", garantindo mais segurança". Start another sentence or cut it.

**Keep the words the team uses:** deploy, merge, PR, bug, log, rollback, deletar, "a lib não suporta X". Replace only what nobody says aloud. "Endereçar o problema" becomes "resolver o problema". In place of "entregar valor", say what gets better. For a reader outside the field, explain the English term.

**Cut empty openers and links,** such as "vale destacar que", "é importante ressaltar" and "no cenário atual". Keep "porque", "então", "mas" and "se", because they carry the reasoning.

**End on the last useful thing.** Chat, tickets and pull requests have no closing line. An email ends with the next step ("Me avisa até quinta se topa.") or just "Obrigado,". Never write "Qualquer dúvida, estou à disposição".

Before:

> Vale destacar que, após análise, foi identificada a emissão em duplicidade do boleto em cenários de falha do pagamento, sendo necessário alinhamento quanto a qual dos dois, o primeiro ou o segundo, deverá ser considerado válido.

After:

> O boleto sai duas vezes quando o pagamento falha. Precisamos definir qual dos dois vale, o primeiro ou o segundo.
