// Framework Matrisi için zenginleştirilmiş framework bilgileri.
// GitHub yıldız sayıları canlı olarak çekilir (useGitHubStars); fallbackStars
// yalnızca API'ye ulaşılamadığında gösterilen yaklaşık değerlerdir (Kas 2026 itibarıyla).

export interface FrameworkRepoInfo {
  /** GitHub "owner/repo" */
  repo: string;
  /** API erişilemezse gösterilecek yaklaşık yıldız sayısı */
  fallbackStars: number;
}

export const FRAMEWORK_REPOS: Record<string, FrameworkRepoInfo> = {
  "LangGraph": { repo: "langchain-ai/langgraph", fallbackStars: 45403 },
  "Google ADK": { repo: "google/adk-python", fallbackStars: 22351 },
  "OpenAI Agents": { repo: "openai/openai-agents-python", fallbackStars: 30870 },
  "CrewAI": { repo: "crewAIInc/crewAI", fallbackStars: 61251 },
  "Pydantic AI": { repo: "pydantic/pydantic-ai", fallbackStars: 21380 },
  "Agno": { repo: "agno-agi/agno", fallbackStars: 43298 },
  "LlamaAgents": { repo: "run-llama/llama_deploy", fallbackStars: 2063 },
  "Smolagents": { repo: "huggingface/smolagents", fallbackStars: 30525 },
  "Mastra": { repo: "mastra-ai/mastra", fallbackStars: 29810 },
  "Microsoft AF": { repo: "microsoft/autogen", fallbackStars: 61968 },
};

export interface FrameworkExtra {
  maker: string;
  firstRelease: string;
  language: string;
  license: string;
  install: string;
  strengths: string[];
  limitations: string[];
  integrations: string;
}

export const FRAMEWORK_EXTRA: Record<string, FrameworkExtra> = {
  "LangGraph": {
    maker: "LangChain",
    firstRelease: "2024",
    language: "Python / JS",
    license: "MIT",
    install: "pip install langgraph",
    strengths: [
      "Siklik graf desteğiyle geri-besleme döngüleri ve dinamik yeniden yönlendirme doğal olarak çalışır",
      "LangSmith ile izleme ve hata ayıklama ekosistemi çok olgun",
    ],
    limitations: [
      "Öğrenme eğrisi dik; basit görevler için soyutlama seviyesi fazla olabilir",
      "Graph tanımları kod yoğun olduğundan küçük projelerde gereksiz karmaşıklık yaratır",
    ],
    integrations: "LangChain · LangSmith · 100+ LLM sağlayıcısı",
  },
  "Google ADK": {
    maker: "Google",
    firstRelease: "2025",
    language: "Python / TS",
    license: "Apache-2.0",
    install: "pip install google-adk",
    strengths: [
      "Gemini ve Vertex AI ile derin, resmi entegrasyon",
      "Hiyerarşik çok ajanlı ağlar ve değerlendirme araçları dahili",
    ],
    limitations: [
      "Tam potansiyeli Google Cloud ekosistemiyle ortaya çıkar",
      "Genç bir çerçeve; topluluk şablonları ve üçüncü parti araçlar sınırlı",
    ],
    integrations: "Gemini · Vertex AI · Cloud Run · Vertex AI Search",
  },
  "OpenAI Agents": {
    maker: "OpenAI",
    firstRelease: "2025",
    language: "Python",
    license: "MIT",
    install: "pip install openai-agents",
    strengths: [
      "Handoff mekanizması minimal ve sezgisel; öğrenmesi kolay",
      "Traces panosuyla adım adım izleme kutudan çıkar",
    ],
    limitations: [
      "OpenAI modellerine yönelik; diğer sağlayıcılarla uyum ikinci planda kalır",
      "Çok ajanlı orkestrasyon desenleri (graf/kuyruk) yerleşik değil",
    ],
    integrations: "OpenAI modelleri · Traces · Guardrails",
  },
  "CrewAI": {
    maker: "CrewAI Inc.",
    firstRelease: "2023",
    language: "Python",
    license: "MIT",
    install: "pip install crewai",
    strengths: [
      "Rol tabanlı model sezgiseldir; iş tanımlarını hızlı prototiplersiniz",
      "Geniş araç kataloğu ve hazır ekip şablonları",
    ],
    limitations: [
      "Uzun ve dallanan akışlarda davranış öngörülebilirliği düşer",
      "Deterministik çıktı gerektiren süreçlerde ince ayar gerektirir",
    ],
    integrations: "100+ araç · OpenAI · Anthropic · Groq · Ollama",
  },
  "Pydantic AI": {
    maker: "Pydantic Services Inc.",
    firstRelease: "2024",
    language: "Python",
    license: "MIT",
    install: "pip install pydantic-ai",
    strengths: [
      "Tip güvenliği ve yapısal çıktı doğrulama birinci sınıf vatandaş",
      "FastAPI/Pydantic ekosistemiyle doğal uyum; üretim dağıtımı kolay",
    ],
    limitations: [
      "Bilinçli olarak hafif çekirdek; yerleşik çok ajanlı orkestrasyon sınırlı",
      "Görsel akış editörü gibi yüksek seviye araçlar yok",
    ],
    integrations: "OpenAI · Anthropic · Gemini · Groq · Bedrock",
  },
  "Agno": {
    maker: "Agno (eski adıyla Phidata)",
    firstRelease: "2023",
    language: "Python",
    license: "MPL-2.0",
    install: "pip install -U agno",
    strengths: [
      "Çok düşük gecikme ve küçük bellek ayak izi; yüksek verimli servisler için ideal",
      "Yerleşik bellek, bilgi tabanı ve izleme (monitoring) bileşenleri",
    ],
    limitations: [
      "Topluluk görece genç; kurumsal ölçekli referanslar sınırlı",
      "Hız odaklı tasarım, bazı soyutlamaları sadeleştirir",
    ],
    integrations: "28+ model sağlayıcısı · PgVector · LanceDB · MongoDB",
  },
  "LlamaAgents": {
    maker: "LlamaIndex",
    firstRelease: "2024",
    language: "Python",
    license: "MIT",
    install: "pip install llama-deploy",
    strengths: [
      "LlamaIndex RAG ekosistemiyle doğal uyum",
      "Mesaj kuyruklu dağıtık dağıtım; Kubernetes dostu servisler",
    ],
    limitations: [
      "llama-agents projesi llama_deploy'e evrildi; API istikrarını izlemek gerekir",
      "Topluluk boyutu diğer büyük çerçevelere göre küçük",
    ],
    integrations: "LlamaIndex · Redis / NATS · Kubernetes",
  },
  "Smolagents": {
    maker: "Hugging Face",
    firstRelease: "2024",
    language: "Python",
    license: "Apache-2.0",
    install: "pip install smolagents",
    strengths: [
      "Minimal çekirdek (~1.000 satır); kod-eylem paradigması şeffaf",
      "Hugging Face Hub modelleri ve araçlarıyla sorunsuz entegrasyon",
    ],
    limitations: [
      "Büyük kurumsal akışlar için soyutlama ve kurumsal özellikler sınırlı",
      "Kod yürütme sandbox yapılandırması kullanıcının sorumluluğunda",
    ],
    integrations: "HF Hub · OpenAI · Anthropic · LiteLLM · vLLM",
  },
  "Mastra": {
    maker: "Mastra AI",
    firstRelease: "2024",
    language: "TypeScript",
    license: "Elastic-2.0",
    install: "npm install @mastra/core",
    strengths: [
      "TypeScript/Next.js projelerinde birinci sınıf geliştirici deneyimi",
      "Workflow, RAG, bellek ve değerlendirme araçları aynı çekirdekte",
    ],
    limitations: [
      "Python tabanlı yapay zekâ araçlarıyla uyum sınırlı",
      "Lisans (Elastic 2.0) bulut sağlayıcı olarak yeniden satışı kısıtlar",
    ],
    integrations: "OpenAI · Anthropic · Gemini · Vercel AI SDK",
  },
  "Microsoft AF": {
    maker: "Microsoft",
    firstRelease: "2023",
    language: "Python / .NET",
    license: "MIT",
    install: "pip install autogen-agentchat",
    strengths: [
      "AutoGen + Semantic Kernel birleşimi; olgun kurumsal desenler",
      "Azure, Microsoft 365, RBAC ve denetim katmanları dahili",
    ],
    limitations: [
      "Azure dışı ortamlarda kurulum ve yapılandırma karmaşıklaşır",
      "Çok katmanlı soyutlama, hata ayıklamayı zaman zaman zorlaştırır",
    ],
    integrations: "Azure OpenAI · Microsoft 365 · Azure AI Search",
  },
};
