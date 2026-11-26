# Using the prepared documents to help staff answer enquiries

Danuela Rovestrardis
<d.Rovestrardis@civic.gov.lt>
To: Project Team <team@fusionailabs.it>; Antonello Carfì <antonello.carfi@fusionailabs.it>
Yesterday, 14:10

Hello everyone,

Thank you for preparing the municipal document pack. We now have a clearer account of what the material contains and which parts still need checking.

Clara would like the next version of the assistant to help colleagues use this information during a conversation. At present, the assistant can understand a resident’s request and collect the relevant details, but staff still have to find the guidance themselves.

Colleagues rarely use the exact wording found in a document. Someone may describe a problem in everyday language, and the useful information may be spread across several passages. We would like the assistant to find the relevant guidance and turn it into a short, practical explanation.

I have attached a PDF with some of the main questions the desk would like to ask, together with what colleagues would expect the assistant to help them understand. These examples should give you a starting point for trying the next version.

Please check which of these questions the supplied material can actually answer. We would rather receive a clear explanation that information is missing than a plausible procedure borrowed from somewhere else.

Please preserve any conditions and exceptions in the documents. Staff should also understand that the assistant explains procedures but does not carry them out.

As an additional improvement, it would be useful to show the document and page supporting an answer, so an employee can check it quickly.

Thank you,

Principality of Latentia
Danuela Rovestrardis
Head of Citizenship Relations
Government of the Principality of Latentia

latentia-client-questions-20.pdf
PDF · 76 KB


Next iteration: connect the prepared corpus to the assistant

Antonello
<antonello.carfi@fusionailabs.it>
To: Project Team <team@fusionailabs.it>
Today, 09:15

Morning team,

Danuela’s request gives us a practical next step. The previous stage prepared the municipal documents; this iteration should connect that prepared corpus to the assistant so it can answer questions using the available evidence.

Please build on the exported chunks from the previous stage. Material excluded or awaiting review must retain that status.

The work should cover four connected capabilities:

Embedding: generate vector representations of the usable chunks and the search query using a compatible embedding model. Make the resulting index reusable across questions.
Retrieval: imagine the requests staff might receive from residents and how they would express them to the assistant. Use the question sheet attached to Danuela’s email as a starting point for identifying what the system should be able to answer. Retrieve passages that contain useful information for those requests, including when the question uses different wording from the documents. Relevant details from the ongoing conversation should help interpret follow-up questions.
Reranking: use voyageai/rerank-2.5-lite through OpenRouter to reassess the retrieved candidates against the question and select the most useful evidence. Compare the results with and without this step; an improvement should be demonstrated rather than assumed.
Answer generation: construct a concise answer from the selected evidence. Preserve conditions, exceptions and distinctions between services. When the evidence is insufficient, the assistant should explain the limitation or ask a useful clarification instead of filling the gap.

I recommend Qdrant as the vector DB. You are free to use another solution if you explain your choice and demonstrate how it meets the same requirements.

Use these embedding models through OpenRouter: openai/text-embedding-3-small, openai/text-embedding-3-large and sentence-transformers/all-minilm-l6-v2. Compare them on the same corpus and questions; choose the lowest-cost model that meets the expected behaviour and briefly justify your choice.

For the main design choices, investigate more than one plausible solution and test the alternatives. Explain which approach you selected and why, using the observed results and considering answer quality, response time, cost and implementation complexity where relevant.

Use the attached questions and expected behaviour to assess the complete flow. Also try alternative phrasings, follow-up questions and requests that the supplied documents cannot answer. The examples are a starting point, not a complete list of everything residents may ask.

When a result is unsatisfactory, distinguish a search failure from an answer-generation failure: finding useful evidence and using it correctly are separate things to assess.

Answer service questions using the prepared documents, without internet search or performing administrative actions.

If you have time: include readable citations in the response, identifying the supporting document and page or section so an employee can check the explanation.

Please finish with a reproducible demonstration and a short account of the alternatives considered, the reasons for your choices, the results obtained and any remaining limitations.

Antonello

Fusion AI Labs
Antonello
Project Lead
Fusion AI Labs
