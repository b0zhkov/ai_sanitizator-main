<div align="center">
  <h1>AI Sanitizator & Rewriter</h1>
  <p>A tool made for sanitizing text from hidden symbols and AI fingerprints and rewriting it to achieve a more human-like tone.</p>
</div>

<br />

## 📖 Overview
The **AI Sanitizator and Rewriter** is a web/desktop application which was designed as a tool to help users turn their AI generated text into something that is more human-like.
This process includes importing text from files, images or just writing it in the text box.
Then the text goes through a well constructed pipeline of sanitization, analysis and rewriting.
With a few seconds of waiting the text is ready to be downloaded or copied.

## ✨ Key Features
- **Versatile Input Support:** The user can import text from different file types (ex. 'html', 'pdf', 'txt', etc), images or just write it in the intened text box.
- **Deep Text Sanitization:** The sanitization process includes the removal of hidden symbols, irregular spacing, zero-width characters, html tags, typical markdown symbols, profanties, emojis, etc.
- **AI Analysis & Scoring:** The analysis process is taking place behind the scenes. It judges the original text inputed by the user for the typical AI/SEO signals which are used to identify AI generated text. These being readability score, uniform sentence length, verb frequency, hedging, excessive usage of filler words, etc.
- **Intelligent Rewriting:** Based on the analysis and a well-constructed prompt, the sanitized text is rewritten to fully remove any AI fingerprints and make it a lot more believable, interesting and human-like.
- **User History & Authentication:** There is also the option to log in or stay as a guest. Logged-in users can view their 50 most recent santized/rewritten texts, while the guest users can only see the text which they have sanitized/rewritten in their current session.

## 🛠️ Technology Stack
- **Backend Framework:** FastAPI, Uvicorn
- **AI & NLP Orchestration:** LangChain, Cloudflare API, spaCy
- **Database:** SQLite with SQLAlchemy ORM
- **Document Processing:** PyMuPDF, docx2txt, BeautifulSoup4
- **OCR Integration:** Google Cloud Vision

## 🚀 Getting Started

### Prerequisites
*   **Python Version**: 3.12 is recommended, 3.14 can be unstable due to some dependencies
*   **Operating System**: Linux (primary), Windows, macOS

### Installation

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd ai_sanitizator-main
   ```

2. **Set up a Virtual Environment**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate  # On Windows use: .venv\Scripts\activate
   ```

3. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Download NLP Model**
   The app attempts to download the spaCy model automatically, but you can install it manually:
   ```bash
   python -m spacy download en_core_web_sm
   ```

5. **Configuration**
   Create a `.env` file in the project root with your credentials:
   ```env
   CF_ACCOUNT_ID=your_cloudflare_account_id
   CF_AI_API_KEY=your_cloudflare_workers_ai_token
   AUTH_SECRET=a_long_random_string
   # only for reading text from images
   GOOGLE_APPLICATION_CREDENTIALS_JSON_B64=base64_of_the_service_account_json
   ```

### Rewriting on Your Own Computer (optional)

Works in English and Bulgarian, without an internet connection or a graphics card. It needs about 8 GB of free memory for one model.

1. Get [llama.cpp](https://github.com/ggml-org/llama.cpp) and the models in the GGUF format:
   - for English: Gemma 4 E2B (Q4_K_M)
   - for Bulgarian: [BgGPT 3 4B](https://huggingface.co/INSAIT-Institute/BgGPT-Gemma-3-4B-IT-GGUF) (Q4_K_M)
   - for one of the detectors: Qwen3 0.6B (Q8_0)
2. `pip install llama-cpp-python`
3. Start the model that writes:
   ```bash
   llama-server -m gemma-4-E2B-it-Q4_K_M.gguf --port 8080 -np 4 -c 12288 --swa-full --cache-ram 0
   ```
   For Bulgarian start a second one with BgGPT on `--port 8081`. Both together need about 12 GB, one of them about 7 GB.

   `--cache-ram 0` keeps the server from collecting old requests in memory, up to 10 GB in our test.
4. Add to `.env`:
   ```env
   LLM_BASE_URL=http://127.0.0.1:8080/v1
   # only if a second server with BgGPT runs next to it; otherwise one model does both languages
   LLM_BASE_URL_BG=http://127.0.0.1:8081/v1
   DETECTOR_MODEL=/path/to/Qwen3-0.6B-Q8_0.gguf
   ```

The page then offers "This computer" next to "Cloud". Without the Qwen3 file only the first detector works.

### Running the Application

1. **Start the Development Server**
   ```bash
   uvicorn web_app.main:app --reload
   ```

2. **Access the Web Interface**
   Open your browser and navigate to: `http://127.0.0.1:8000`

### Running the Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

The tests do not call the language model and need no keys.

## ❓ Troubleshooting

*   **Missing API Key:** Ensure your `.env` file exists and contains valid `CF_ACCOUNT_ID` and `CF_AI_API_KEY` values.
*   **Model Load Error:** Run `python -m spacy download en_core_web_sm` to install the required English NLP model.
*   **Port in Use:** If port 8000 is taken, start the server on a different port:
    ```bash
    uvicorn web_app.main:app --reload --port 8080
    ```
*   **ModuleNotFoundError for OCR/Deployment:** Ensure all dependencies from `requirements.txt` are installed, particularly when deploying to platforms like Vercel.