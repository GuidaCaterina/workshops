# Staff need to check what actually happened

Clara Varen
<c.varen@civic.gov.lt>
To: Antonello Carfì <antonello.carfi@fusionailabs.it>; Project Team <team@fusionailabs.it>
Yesterday, 15:20

Hello Antonello,

Colleagues can explain our procedures, but residents often return with a different question: what has happened to their particular request? At busy times, staff move between several systems while the resident is still waiting at the desk.

A resident was recently told that a repair had been completed because a visit appeared in the system. The visit had actually been an inspection, and work was still outstanding. We need to avoid giving that kind of assurance.

Could we try an assistant that checks the available records and prepares a short response for the employee? It should make clear what has been confirmed, what remains unknown and what the employee needs to do next.

For the trial, please include housing repairs and waste collections. Sometimes both come up in the same conversation. Please preserve any disagreement between what a resident reports and what a service team has recorded, rather than deciding that one account must be wrong.

If the employee has not provided enough information to identify the case, a useful question is better than a guess. If the records cannot answer an enquiry, please say so plainly.

The assistant must not change records, make bookings or close requests. It should help colleagues investigate, not make administrative decisions on their behalf. The employee remains responsible for checking and using the proposed response.

Best,

Principality of Latentia
Clara Varen
Director of Civic Services
Government of the Principality of Latentia


A separate pilot for municipal-system access

Antonello
<antonello.carfi@fusionailabs.it>
To: Project Team <team@fusionailabs.it>
Today, 08:30

Morning team,

We have agreed to treat Clara’s request as a separate integration pilot. Start a fresh application; you do not need the previous assistant or document pipeline. The history in this mailbox is background to the engagement, not a code dependency.

Build a command-line agent that investigates an employee’s request using the municipal API and prepares a response for review. The agent should choose the relevant lookups from the request and the observations it receives, rather than return an answer based only on what the model already knows.

The starting material for this pilot is the client brief and the server-only repository linked in the following email, with instructions to run its API locally. That repository is not an agent starter: build your agent separately. There is no starter agent, client wrapper, prepared corpus or prescribed model. Choose your implementation and record the model/provider configuration you actually use.

Begin with one investigator that can handle the supported services. Then compare it with a division of responsibility between service specialists. Use the same enquiries for the comparison: we need to understand what the coordination adds, what it costs and where information can be lost or misinterpreted.

Please make the work inspectable. For a demonstration, we should be able to follow the actual requests, their arguments, the returned records, any transfer of work and the point at which the application answered or stopped. An explanation invented after the event is not a substitute for those records.

We cannot leave an enquiry running indefinitely. Put practical limits on the work and the employee’s wait. A missing reference, an unavailable service and an investigation that stopped before completion must remain distinguishable.

Use the live training records and the short operational guidance available through the API. Do not rebuild document ingestion or retrieval, search the internet for substitute municipal facts, or develop a graphical interface for this pilot.

By the end of the day, please bring:

A reproducible command-line demonstration that handles a straightforward enquiry, a cross-service request and cases where information is missing or a service is unavailable.
The executed calls and returned records supporting the demonstration, plus checks of the complete user-facing behaviour. Include alternative wording and a request the application cannot fulfil.
A short comparison of the single-investigator and specialist designs, with observed quality, response time and model usage where available. Explain your choices and the limitations; do not assume more agents means a better result.
An incomplete but honest investigation is preferable to a confident answer that the records do not support.

Antonello

Fusion AI Labs
Antonello Carfì
Project Lead
Fusion AI Labs


Municipal training systems — connection details

Antonello
<antonello.carfi@fusionailabs.it>
To: Project Team <team@fusionailabs.it>
Today, 08:40

Morning team,

For this pilot, run the municipal training server locally on your own machine. The repository below contains only the read-only API, its synthetic records and launch instructions; it does not contain an agent or the reference solution.

Read-only municipal API server — GitHub
You will need Git and uv. The server uses Python 3.12; uv can install the required interpreter if it is not already available. If GitHub asks you to sign in, use the account granted access to the repository and contact me if access is missing. Repository access is separate from the municipal API, which requires no credentials.

In a terminal, run these commands in order:

git clone https://github.com/FusionAI-Academy/workshop_7_server.git
cd workshop_7_server
uv sync --frozen --no-dev
uv run --frozen --no-dev main.py --host 127.0.0.1 --port 8000

Keep that terminal running while you work. Open the local links below after the server has started; stop it with Ctrl-C when you are finished. No model credentials or GPU are needed to run the server.

Base URL: http://localhost:8000

Localhost refers to your own machine, not a shared teacher host or the website displaying this mailbox. Run the API and your agent in the same local environment. Your agent’s tool functions make the HTTP calls; the external model service does not connect to localhost itself. If you use a remote notebook or container, its localhost is not automatically your laptop: make the API reachable from that environment and forward the port if needed for browser access.

Connection check and snapshot clock
API endpoint documentation
OpenAPI contract (JSON)
Available case references

The documentation describes these read-only interfaces:

GET /cases — discover case references; optionally filter by service.
GET /cases/{reference} — read a case’s recorded details, location and event date.
GET /repairs/{reference}/visits — read the recorded visits for a repair case.
GET /collections — supply address_id and date (YYYY-MM-DD) to read collection records.
GET /service-notices — supply service, area and date (YYYY-MM-DD) to read matching notices.
GET /service-rules/{service} — read the short operational guidance for repairs or waste.

The municipal API requires no credentials and exposes no write operations. Any credentials needed for your chosen model service belong in your own configuration, not in requests to the municipal endpoints.

Each local server contains the same fixed synthetic records. Queries do not change them, and teams run independent copies. The snapshot is fixed at 27 November 2026, 09:00 CET: use that clock when interpreting words such as “yesterday”, not the date on your laptop. Repeating a query or restarting the server does not advance the snapshot.

For initial enquiries, colleagues suggested HOU-218, HOU-219 and WST-310. The case list provides other references. Try an enquiry involving both services, one without a usable reference and one where the resident’s report differs from the recorded outcome.

Some feeds deliberately return an unavailable response in this training snapshot, as described by the API. This does not mean your local server failed to start. A case record may still be accessible when a related visit or collection feed is not. Please preserve that distinction in the response to the employee.

Build your agent in a separate project and connect it through HTTP. Leave the server code and records unchanged, and do not bypass the API by reading its JSON files directly. If port 8000 is already in use, choose another port with --port and use the matching base URL in your agent and browser. No previous workshop application is needed.

Antonello

Fusion AI Labs
Antonello Carfì
Project Lead
Fusion AI Labs


Please include an unavailable-system example

Clara Varen
<c.varen@civic.gov.lt>
To: Project Team <team@fusionailabs.it>
Today, 13:45

Hello team,

One more point for this afternoon’s demonstration.

If a repair record can be checked but the collection system is unavailable, staff need to see which part of the enquiry has actually been investigated. They should not have to infer this from a vague apology at the end.

The opposite distinction matters too. If the collection outcome is recorded but an additional service-notice feed cannot be reached, please do not discard the useful information that was available. Explain the gap without turning it into an invented explanation.

Similarly, a notice about another district should not become the explanation for this resident’s problem. And a planned recovery date is not a confirmed booking.

Please show us a request with no usable case reference, a resident account that conflicts with a crew record, and a request to change or close a case. Staff need to see where the assistant asks, checks, stops or hands the matter back to them.

Could you include those situations as well as a straightforward enquiry? We would like to understand the limits before anyone relies on a reassuring answer at the desk.

Thank you,

Principality of Latentia
Clara Varen
Director of Civic Services
Government of the Principality of Latentia
