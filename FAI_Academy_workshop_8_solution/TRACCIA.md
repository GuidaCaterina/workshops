# Latentia repairs pilot — preparation for release day

Antonello Carfì  
<a.carfi@fusionailabs.it>  
To: Latentia Civic Assistant Project Team <team@fusionailabs.it>  
Today, 09:00

Hi team,

Clara has asked us to show how the assistant could help front-desk staff with housing repairs. Her message is below. You have two weeks to build and test a working version. A browser interface for front-desk staff is welcome but not required. The attached Latentia Delivery Pack describes what to bring, the two HTTP interfaces, and how to check your setup.

Use the twelve original policy PDFs, including the scanned copies, from Danuela's earlier Project Desk email, Municipal service documents for the next stage, for development and testing. For the final acceptance test, be ready to upload and query other municipal policy PDFs of the same kind that you have not seen before. Your app must make those PDFs searchable without a code change or a prebuilt index.

Before release day, build your own small dummy case service from the attached contract. Give it synthetic cases and make sure it saves test records so you can check that a confirmed write appears and a canceled one does not. The hosted case service does not open to teams until release day. I will send your team's access token privately that day. Keep the service URL and token configurable, and use the case list to discover which records are available instead of assuming their names or references.

On release day, we will use a shared NVIDIA DGX Spark, an ARM64 machine that will run the team applications and serve the models locally. Your team will start the models it needs with vLLM on that machine and connect the app to those endpoints. This includes generation and embeddings. You can develop on your own computer. By the end of the first week, build your Docker image for linux/arm64 and run the smoke check in your development environment. You do not need access to the shared machine before the event.

We will open with a five-minute presentation per team, before anyone deploys. Bring two slides or an equivalent one-page visual. Show how the assistant works through the repair enquiry, then show the test command, your baseline results, and one piece of evidence from your run. Use a screenshot or a saved transcript if a live demo would take too long. Then we will deploy, rerun the tests against the hosted services, and decide whether the evidence supports a pilot. Please be ready to explain a no-go as clearly as a go.

If anything is unclear or you run into problems, email me at a.carfi@fusionailabs.it. If you need access to any additional models on OpenRouter for development, send me the model names at the same address. The final run will still use vLLM on the Spark.

Antonello

Fusion AI Labs  
Antonello Carfì  
Project Lead  
Fusion AI Labs

**Attachment: LATENTIA-DELIVERY-PACK.pdf**

---

## What we need before a housing repairs trial

From: Clara Varen <c.varen@civic.gov.lt>  
Sent: Friday, 27 November 2026 16:00  
To: Antonello Carfì <a.carfi@fusionailabs.it>  
Subject: What we need before a housing repairs trial

Hello Antonello,

A resident can come back after a visit and ask if their repair is finished. The visit may only have been an inspection. Staff need to check what actually happened, explain what is still unknown, and point the resident to the guidance that applies. Could we show a colleague handling that enquiry, then leaving a note for the repairs team if there is something to check?

Colleagues also need to record a repair when a resident reports it for the first time. Whether they are opening a case or adding a note, please show them what will be saved and let them decide whether to save it. If they change their mind, nothing should be recorded. Recording a report or a note does not book a visit or contact the resident.

Staff should be able to load the policy documents we supplied and check where the assistant found its advice. If it cannot check the record or find the guidance, I would rather it say so than give an assurance we cannot keep. We want to see whether the assistant can do this reliably on infrastructure under our control before we ask staff to rely on it.

Thank you,

Principality of Latentia  
Clara Varen  
Director of Civic Services  
Government of the Principality of Latentia