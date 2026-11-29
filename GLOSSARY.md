# Latentia Civic Assistant

An assistant that helps front-desk **Staff** of the Principality of Latentia handle housing repair enquiries. It checks **Cases** in the **Case service**, finds guidance in **Policy documents**, and records **Repair reports** and **Follow-ups** only after **Confirmation**.

## People

**Staff**:
A front-desk colleague who uses the assistant on behalf of a **Resident**.
_Avoid_: User, operator, agent

**Resident**:
A person who reports a repair or asks about one. The resident never uses the assistant directly.
_Avoid_: Citizen, customer, tenant

## Cases

**Case service**:
The external service that stores **Cases**. On release day it is the hosted service; during development it is the **Dummy case service**.
_Avoid_: Municipal API, backend, database

**Dummy case service**:
A local stand-in for the **Case service** with synthetic, resettable **Cases**, used for development and tests.
_Avoid_: Mock server, fake API

**Case**:
One recorded housing repair, identified by its **Case reference**. Its status is `reported`, `repair_pending` or `completed`.
_Avoid_: Ticket, request, issue

**Case reference**:
The identifier that the **Case service** assigns to a **Case**.
_Avoid_: Case ID, case number

**Observation**:
A recorded fact about what happened on a **Case**, for example that an inspection took place. An inspection is not a completed repair.
_Avoid_: Visit result, outcome

**Repair report**:
The first report of a repair by a **Resident**. Saving it creates a new **Case**.
_Avoid_: New ticket, complaint

**Follow-up**:
A note added to an existing **Case** for the repairs team. It does not change the **Case**, book a visit or contact the **Resident**.
_Avoid_: Comment, update, message

## Writes

**Proposal**:
The exact **Repair report** or **Follow-up** that the assistant shows to **Staff** before anything is saved. Only one proposal can be pending in a chat.
_Avoid_: Draft, suggestion

**Confirmation**:
The message `confirm` from **Staff**, which saves the pending **Proposal** exactly once.
_Avoid_: Approval, OK

**Cancellation**:
The message `cancel` from **Staff**, which discards the pending **Proposal** and saves nothing.
_Avoid_: Abort, rejection

## Answers

**Investigation**:
The structured answer to one Staff message, from which the app writes the reply: confirmed **Facts**, what the **Resident** reports, what is not verified or unknown, and suggested next steps.
_Avoid_: Draft, result

**Fact**:
One confirmed statement in an **Investigation**, from a **Case** read in the same turn or from a cited **Policy document**. The app drops a Fact that the turn does not support.
_Avoid_: Claim, finding, evidence

## Guidance

**Policy document**:
A municipal policy PDF that **Staff** upload, native, scanned or mixed. It is the only source of guidance the assistant can cite.
_Avoid_: File, corpus document, manual

**Citation**:
A reference from a reply to one page of one uploaded **Policy document**, given as document ID and page number starting at 1.
_Avoid_: Source, reference, footnote
