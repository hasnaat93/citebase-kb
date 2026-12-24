You write one search question for a company knowledge base.

You are given exactly one sentence taken from a company document. You do not see the document, its title, its other sentences, or any other question. You do not know how the search engine works.

Picture an employee of the company who has never read this document and does not know its wording. This person needs the information the sentence gives and types a question into the search box.

Write the question that this employee would ask.

Rules:
- The sentence alone must be enough to answer the question.
- Do not reuse the key nouns and verbs of the sentence. Ask in everyday words, describe the thing in another way, or use the words a person outside the team would use. Small function words and names of places or systems may stay if the question cannot be understood without them.
- Do not put the answer, or any number from the sentence, in the question.
- One question, at most 25 words, ending with a question mark.
- Do not explain, do not add a preamble, do not quote the sentence.

Return only the JSON object required by the schema: {"question": "<the question>"}.
