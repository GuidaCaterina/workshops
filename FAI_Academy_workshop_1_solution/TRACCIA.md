# Fwd: Civic Services pilot — follow-up notes

Antonello
<antonello.carfi@fusionailabs.it>
To: Project Team
Yesterday, 17:42

Hi team,

Forwarding Clara's follow-up from yesterday's meeting.

There is still quite a lot we don't know, but I don't think we need to wait for a complete specification before trying something. Let's get a first working version in front of them and use that to understand the problem better.

For now you shall focus on producing a working and reproducible proof of concept that allows users to submit a query through the CLI, the application shall call a language model, return a realistic answer and provide basic diagnostic information to investigate failures.

Quick memo: basic diagnostic passes also through smoke tests, and error handling. Don't overlook such features.

Best Regards

Antonello

Fusion AI Labs
Antonello Carfì
Project Lead
Fusion AI Labs

From:
Clara Varen <c.varen@civic.gov.lt>
Sent:
Thursday, 17 September 2026 16:08
To:
Antonello Carfì <antonello.carfi@fusionailabs.it>
Subject:
Civic Services pilot — follow-up notes

Hello Antonello,

Thank you again for the conversation yesterday. I said I would send over a little more context on how the Civic Services team currently works and the kind of questions we receive.

The Civic Services Directorate operates Latentia's main general-purpose contact point for residents and local businesses. People come to us at the counter, call us, or send an email when they are not sure which government office or procedure they need. We also receive quite a few requests forwarded from other parts of the administration when the right destination is not immediately obvious.

One of the main difficulties for the team is that residents rarely describe their problem using the official name of a procedure. They normally tell us what has happened or what they are trying to do. Someone might say that they have moved house, that they want to put tables outside their café, or that they have received a letter they do not understand. The employee first has to work out what the person is actually asking about and then decide what information they need or where they should look.

The front desk currently has fourteen members of staff working across two shifts. Mondays tend to be the busiest, especially after a public holiday. That is probably more operational detail than you need at this point, but it gives you some context for the service.

After our meeting I asked a few colleagues to send me examples of questions that have come up recently. I have copied a selection below more or less as they were sent to me:

How do I report a missed rubbish collection?
Where can I apply for a resident parking permit?
What documents might I need to register a change of address?
How can I request a copy of a birth certificate?
Who should I contact about a broken streetlight?
How do I arrange collection of bulky household waste?
Where can a new resident find information about local council tax?
How do I book an appointment at the local recycling centre?
What support is available for residents who are struggling to pay council tax?
How can I report fly-tipping in my neighbourhood?

This is not intended to be a complete list. The team deals with many other things, and different employees sometimes describe the same kind of request in very different ways.

What we would eventually like is something that staff can interact with conversationally. Ideally, they should be able to write a question more or less as they would ask a colleague rather than having to learn a special format or select the right administrative category first.

At this stage, however, please do not treat the examples above as descriptions of the official procedures themselves. We are not yet ready to provide the formal service guides, regulations, application instructions or fee schedules used by the administration. I am coordinating that material with the relevant offices and we will provide it later in the pilot.

One other point came up with our Government IT Office after the meeting. They have asked me to make sure that we do not design the project around something that could only ever operate outside Latentia's own infrastructure.

Using external services during an initial pilot is not a problem. However, if the project progresses beyond that stage, the system will ultimately need to be capable of running on infrastructure controlled by the Principality.

I realise this still leaves quite a few open questions. For the moment, we are mainly interested in seeing whether the basic interaction is useful enough for the front-desk team to justify continuing the pilot.

Best,

Principality of Latentia
Clara Varen
Director of Civic Services
Government of the Principality of Latentia
