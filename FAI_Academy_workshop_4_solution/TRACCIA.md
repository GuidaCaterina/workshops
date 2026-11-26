# How we sort requests at the front desk, and what we need to know

Danuela Rovestrardis
<d.Rovestrardis@civic.gov.lt>
To: Project Team <team@fusionailabs.it>
Today, 09:00

Hello everyone,

Clara asked me to explain how we sort requests at the front desk and what we usually need to find out before we can help. Residents rarely arrive saying which category their question belongs to. They tell us what happened, sometimes starting with the bus journey or the letter they cannot find, and we work out the subject together.

We use six everyday headings: certificates, residence, parking, fees, appointments and complaints. We also keep other and unknown for the requests that do not belong neatly in those groups or that we have not yet understood. The headings help us keep track of the work; they are not a list of official procedures.

For certificates, we need to know which certificate the person means, what they want to do with it, and the full name of the person it is for. Asking for a new copy is a different request from correcting something on an existing certificate, for example. It also helps to know what they intend to use it for and whether they need it by a particular date, but we can start without those last two details. Someone mentioning a wedding does not always mean they want a marriage certificate; it is better to ask.

For residence, the essentials are what residence or address change they need help with, the address concerned, and when the change takes effect. If they know their previous address or have a reference from an earlier request, those are useful extra details. People sometimes give us the old address first and only correct it later, so please make sure the correction carries through. Our new street signs have prompted quite a few conversations lately, although a comment about a sign is not itself an address-change request.

With parking, we need to understand what they want to do with the permit, which parking area or address it concerns, and the vehicle registration. An existing reference and the permit expiry date are helpful if available, but they are not the first things we insist on. A resident saying they have changed cars should not leave us assuming the registration on the old permit is still the one to use.

For fees, please establish which municipal fee or service they mean, what the issue is, and what help they want. “There is something wrong with my bill” leaves us needing to ask a little more: perhaps they do not understand a charge, think they have paid twice, or want help finding how to pay. A notice reference and the amount can make the conversation easier, if they have them handy. We do not need to hold up the first conversation while someone searches every drawer for the notice.

For appointments, we need the service involved, whether the person wants to book, change or cancel, and the relevant date and time. For a new booking, that means their preferred date and time; for a change or cancellation, it means the existing appointment date and time. A booking reference is useful if they have one. Any accessibility needs are useful to note as well, and should be passed on when mentioned even though we do not need them to identify every appointment request. Tuesday mornings tend to be busy at our desk, but that is just an observation, not advice about which slots are available.

For complaints, we need to know the service or kind of problem, where it is happening, and a description of what the person wants to report. When they first noticed it and any reference from an earlier report are useful additions. “It is still broken” is not enough if we do not yet know what “it” is or where to find it. Please do not turn a complaint into a claim that an inspection or repair has already been arranged.

Other means we understand what the person wants, but it falls outside those six usual topics. Unknown means we do not yet understand the request well enough to put it anywhere. If someone says only “I need help with a letter”, we should ask what the letter concerns rather than put it into other and move on. Once they explain, the heading may change. A request that touches several topics may also need a question about what they want help with first.

The main details I have described for each topic are the ones staff normally need before dealing with the request. If one is missing, ask for it without making the resident repeat what they have already told us. The additional details are helpful when offered, but their absence should not automatically prevent us from continuing. Please leave things we have not been told as unknown rather than filling the gaps with a likely answer.

The analytics team would also like us to be able to look back at the kinds of requests we handle, which details are most often missing, and how often we have to ask another question. It would be useful if the assistant could keep a clear account of the current request as the conversation develops. Having enough information to understand a request does not mean a fee has been checked, a permit approved or an appointment booked. This note describes how we organise the conversation; official service instructions will come separately.

I have also attached a spreadsheet with anonymised examples of front-desk interactions. They may help you.

I hope this gives you a feel for the desk. The biscuit tin is usually empty by the afternoon, but the questions keep coming.

Best,

Principality of Latentia
Danuela Rovestrardis
Head of Citizenship Relations
Government of the Principality of Latentia

frontdesk_interactions.csv
Frontdesk interactions · Cloud folder


Next iteration: classify, track and log the current request

Antonello
<antonello.carfi@fusionailabs.it>
To: Project Team
Today, 09:15

Morning team,

have you received the email from the frontdesk office sent this morning? It gives us a clearer picture of how the front desk understands requests and which information matters for each topic.

I would like the next iteration of the assistant to include a triage system that classifies requests and keeps track of the relevant information as the conversation develops, following the guidance Danuela has provided. The assistant should recognise when it needs to ask for more information before continuing.

Please also log the requests in a structured form, so we can later understand which topics come up most often and where residents tend to need clarification. I will leave the design and implementation choices to you. Understanding the request and deciding how to respond are related responsibilities, but it should be possible to assess how well we are doing each.

I have attached a few examples of malformed model responses to give you a feel for the issues we may encounter. A response can look convincing and still be incomplete or inconsistent. Please consider how the assistant should behave when the information returned by the model cannot be relied on.

Danuela’s note is operational guidance for triage, not official municipal documentation. Collecting enough details does not authorise the assistant to approve a permit, verify a charge or book an appointment. Those capabilities and authoritative service information will come later.

Antonello

Footnote: Now that the chat assistant is getting more capable, it would be a great time to develop a simple user interface where the user can chat with the assistant during a demonstration to the client. The front desk has not requested this feature yet, but it would be useful for them to get ideas about the direction the development may lead to, and for us this could mean precious feedback. I have also attached an image illustrating how the user interface could look; you can view it by clicking its attachment card.

Click either attachment to open the cloud folder.

Fusion AI Labs
Antonello Carfì
Project Lead
Fusion AI Labs

malformed_triage_responses.json
Model response examples · Cloud folder
user-interface-concept.png
User interface concept · Cloud folder
