# Additional front-desk examples and first feedback

Clara Varen
<c.varen@civic.gov.lt>
To: Project Team <team@fusionailabs.it>
Yesterday, 16:20

Hello everyone,

A few colleagues have now tried the first version using recent enquiries. The conversational approach feels natural to them, and they liked being able to describe a situation without first choosing an administrative category.

The results were less consistent when a request was vague, contained more than one issue, or left out an important detail. In a few cases, changing only a couple of words led to a noticeably different interpretation. Some answers also sounded more certain than the information available to the assistant justified.

The staff felt it would be better for the assistant to acknowledge when it is unsure and ask a useful follow-up question rather than fill in the gaps itself. They sent me a few of the more difficult examples they used:

They also asked whether we can tell if the assistant has picked out the important details in a request, such as a person's name, a reference number, an amount, or a date. In a few situations it would be useful to know whether a request appears routine or needs prompt attention, even when the resident does not use the word urgent. We do not yet have an official classification for this, but the front-desk team can provide their own view of which examples need quicker attention.

“My name is Elena Maric, my application reference is CS-4827, and I paid 75 euros for the permit last Tuesday. Where should I send the receipt?”
“The appointment is booked for tomorrow at 10:30, and the reference number is LT-2048. Which details should I include in the request?”
“I am Marco Bianchi. I sent the form on 3 April, but I cannot find the confirmation number. Could you check whether the form was received?”
“Bonjour, my name is Claire Dubois. Mon numéro de dossier est FR-7719 and the amount paid was 42,50 euros. Pouvez-vous confirmer que ces informations sont bien enregistrées ?”
“The letter mentions 03/04 and case LT-3301, but it does not say which date format is intended. It was issued to Sofia Rinaldi. Could you tell me whether this means 3 April or 4 March?”
“I would like to report a streetlight that stopped working yesterday outside 14 Valley Road. Nobody has been injured.”
“My appointment is tomorrow morning and I still do not know which documents to bring. Can you tell me what I should prepare?”
“A water pipe is leaking at the entrance of the public library, and staff are moving people away from the area.”
“My permit runs out soon, but I have also moved since it was issued. I am travelling tonight and need to know what to do.”
“The road has swallowed the drain cover outside the school again, and children walk past it every morning.”

As before, these are examples of how people speak to the front desk, not descriptions of the official procedures or the correct answers. We still need to coordinate the formal guidance with the relevant offices.

For the moment, it would be useful to know whether the assistant can handle these kinds of variations more reliably and whether we can tell when a change has genuinely improved the experience for staff.

Best,

Principality of Latentia
Clara Varen
Director of Civic Services
Government of the Principality of Latentia


What we learned from the first prototype

Antonello
<antonello.carfi@fusionailabs.it>
To: Project Team
Today, 09:15

Morning team,

Clara's feedback confirms that the prototype is useful enough to continue, but it also exposes a couple of issues we should address before the application grows much further.

While preparing the first demonstration, several small changes affected more of the application than expected. It was also difficult to tell whether improving one example had made the behaviour worse for another. That will become increasingly risky as the client sends us more varied material.

For the next iteration, we need the application to be easier to evolve and we need repeatable evidence that a change has actually helped. Clara's original questions and the additional examples from yesterday give us a useful starting point, including both straightforward and ambiguous requests.

Please use a prompt along the lines of the attached municipal front-desk assistant prompt. It should keep the answer concise, return exactly one valid JSON object, extract information that is central to the resident's question, leave unsupported details null rather than inventing data, and classify urgency conservatively: use routine by default, and time_sensitive or urgent only when the resident explicitly describes a deadline or urgent situation.

The goal is not to make the assistant invent answers to procedures we have not received. We should be able to see where it performs well, where it fails, and whether it responds appropriately when the available information is incomplete.

Antonello

Fusion AI Labs
Antonello Carfì
Project Lead
Fusion AI Labs
municipal_assistant_v2.txt
Prompt · 1 KB
