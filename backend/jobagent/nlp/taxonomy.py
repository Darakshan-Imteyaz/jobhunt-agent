"""Multi-profession skill and role taxonomy used by the deterministic (non-AI) pipeline.

Each skill maps a canonical name to aliases. Matching is case-insensitive unless the
canonical entry is listed in ``CASE_SENSITIVE`` (very short / ambiguous tokens).
Users can extend skills through their profile; unknown skills they add are matched
literally.
"""
from __future__ import annotations

# category -> {canonical: [aliases]}
SKILLS: dict[str, dict[str, list[str]]] = {
    "Programming languages": {
        "JavaScript": ["javascript", "js", "es6", "ecmascript"],
        "TypeScript": ["typescript", "ts"],
        "Python": ["python", "python3"],
        "Java": ["java"],
        "Kotlin": ["kotlin"],
        "Swift": ["swift"],
        "Objective-C": ["objective-c", "objective c"],
        "C": ["C"],
        "C++": ["c++", "cpp"],
        "C#": ["c#", "csharp"],
        "Go": ["golang", "Go"],
        "Rust": ["rust"],
        "Ruby": ["ruby"],
        "PHP": ["php"],
        "Scala": ["scala"],
        "R": ["R"],
        "Dart": ["dart"],
        "SQL": ["sql"],
        "Bash": ["bash", "shell scripting", "shell script"],
        "MATLAB": ["matlab"],
        "Elixir": ["elixir"],
    },
    "Frontend": {
        "React": ["react", "react.js", "reactjs"],
        "Next.js": ["next.js", "nextjs"],
        "Vue.js": ["vue", "vue.js", "vuejs"],
        "Nuxt": ["nuxt", "nuxt.js"],
        "Angular": ["angular", "angularjs"],
        "Svelte": ["svelte", "sveltekit"],
        "HTML": ["html", "html5"],
        "CSS": ["css", "css3"],
        "Sass": ["sass", "scss"],
        "Tailwind CSS": ["tailwind", "tailwindcss", "tailwind css"],
        "Redux": ["redux", "redux toolkit"],
        "Webpack": ["webpack"],
        "Vite": ["vite"],
        "jQuery": ["jquery"],
        "Responsive design": ["responsive design", "responsive web design"],
        "Web accessibility": ["accessibility", "wcag", "a11y"],
        "GraphQL": ["graphql", "apollo"],
        "React Native": ["react native"],
        "Flutter": ["flutter"],
    },
    "Backend": {
        "Node.js": ["node.js", "nodejs", "node"],
        "Express": ["express", "express.js", "expressjs"],
        "NestJS": ["nestjs", "nest.js"],
        "Django": ["django"],
        "Flask": ["flask"],
        "FastAPI": ["fastapi"],
        "Spring Boot": ["spring boot", "spring", "springboot"],
        ".NET": [".net", "dotnet", "asp.net", ".net core"],
        "Ruby on Rails": ["rails", "ruby on rails"],
        "Laravel": ["laravel"],
        "REST APIs": ["rest", "restful", "rest api", "rest apis", "restful apis"],
        "Microservices": ["microservices", "microservice"],
        "gRPC": ["grpc"],
        "Kafka": ["kafka"],
        "RabbitMQ": ["rabbitmq"],
        "Redis": ["redis"],
    },
    "Databases": {
        "PostgreSQL": ["postgresql", "postgres"],
        "MySQL": ["mysql"],
        "MongoDB": ["mongodb", "mongo"],
        "SQLite": ["sqlite"],
        "Oracle Database": ["oracle db", "oracle database", "pl/sql"],
        "SQL Server": ["sql server", "mssql", "t-sql"],
        "Elasticsearch": ["elasticsearch", "opensearch"],
        "DynamoDB": ["dynamodb"],
        "Cassandra": ["cassandra"],
        "Snowflake": ["snowflake"],
        "BigQuery": ["bigquery"],
        "Redshift": ["redshift"],
    },
    "Cloud & DevOps": {
        "AWS": ["aws", "amazon web services"],
        "Azure": ["azure", "microsoft azure"],
        "Google Cloud": ["gcp", "google cloud", "google cloud platform"],
        "Docker": ["docker", "containers"],
        "Kubernetes": ["kubernetes", "k8s"],
        "Terraform": ["terraform"],
        "Ansible": ["ansible"],
        "CI/CD": ["ci/cd", "ci cd", "continuous integration", "continuous delivery", "continuous deployment"],
        "Jenkins": ["jenkins"],
        "GitHub Actions": ["github actions"],
        "GitLab CI": ["gitlab ci", "gitlab"],
        "Linux": ["linux", "unix"],
        "Prometheus": ["prometheus"],
        "Grafana": ["grafana"],
        "Nginx": ["nginx"],
        "Helm": ["helm"],
        "Serverless": ["serverless", "aws lambda", "lambda"],
        "Site reliability": ["sre", "site reliability"],
        "Networking": ["tcp/ip", "networking", "dns"],
        "Security": ["cybersecurity", "information security", "appsec", "owasp", "siem"],
    },
    "Testing & QA": {
        "Automated testing": ["automated testing", "test automation", "automation testing"],
        "Unit testing": ["unit testing", "unit tests"],
        "Jest": ["jest"],
        "Cypress": ["cypress"],
        "Playwright": ["playwright"],
        "Selenium": ["selenium", "webdriver"],
        "Pytest": ["pytest"],
        "JUnit": ["junit"],
        "Manual testing": ["manual testing", "functional testing", "regression testing"],
        "API testing": ["api testing", "postman"],
        "Performance testing": ["performance testing", "load testing", "jmeter", "k6"],
        "Appium": ["appium"],
        "TDD": ["tdd", "test-driven development", "test driven development"],
    },
    "Data & Analytics": {
        "Excel": ["excel", "ms excel", "microsoft excel", "advanced excel", "vlookup", "pivot tables"],
        "Power BI": ["power bi", "powerbi"],
        "Tableau": ["tableau"],
        "Looker": ["looker", "looker studio", "google data studio"],
        "Pandas": ["pandas"],
        "NumPy": ["numpy"],
        "Statistics": ["statistics", "statistical analysis", "hypothesis testing", "a/b testing", "ab testing"],
        "Data visualization": ["data visualization", "data visualisation", "dashboarding"],
        "ETL": ["etl", "elt", "data pipelines", "data pipeline"],
        "Apache Spark": ["spark", "pyspark", "apache spark"],
        "Airflow": ["airflow"],
        "dbt": ["dbt"],
        "Hadoop": ["hadoop", "hive"],
        "Data modeling": ["data modeling", "data modelling", "dimensional modeling"],
        "Google Analytics": ["google analytics", "ga4"],
    },
    "AI & ML": {
        "Machine learning": ["machine learning", "ml"],
        "Deep learning": ["deep learning"],
        "TensorFlow": ["tensorflow", "keras"],
        "PyTorch": ["pytorch"],
        "scikit-learn": ["scikit-learn", "sklearn"],
        "NLP": ["nlp", "natural language processing"],
        "Computer vision": ["computer vision", "opencv"],
        "LLMs": ["llm", "llms", "large language models", "generative ai", "genai", "prompt engineering", "rag"],
        "MLOps": ["mlops", "mlflow", "kubeflow"],
    },
    "Mobile": {
        "Android": ["android"],
        "iOS": ["ios"],
        "SwiftUI": ["swiftui"],
        "Jetpack Compose": ["jetpack compose"],
    },
    "Design": {
        "Figma": ["figma"],
        "Sketch": ["sketch"],
        "Adobe XD": ["adobe xd"],
        "Adobe Photoshop": ["photoshop"],
        "Adobe Illustrator": ["illustrator"],
        "UI design": ["ui design", "user interface design", "visual design"],
        "UX design": ["ux design", "user experience", "ux"],
        "User research": ["user research", "usability testing", "user interviews"],
        "Wireframing": ["wireframing", "wireframes"],
        "Prototyping": ["prototyping", "prototypes"],
        "Design systems": ["design systems", "design system"],
        "Interaction design": ["interaction design"],
    },
    "Product & Project": {
        "Product management": ["product management", "product roadmap", "roadmapping"],
        "Agile": ["agile", "agile methodologies"],
        "Scrum": ["scrum", "scrum master"],
        "Kanban": ["kanban"],
        "Jira": ["jira"],
        "Confluence": ["confluence"],
        "Requirements gathering": ["requirements gathering", "requirement analysis", "requirements analysis", "brd", "frd", "user stories"],
        "Stakeholder management": ["stakeholder management", "stakeholder communication"],
        "Project management": ["project management", "project planning", "pmp", "prince2"],
        "Business analysis": ["business analysis", "gap analysis", "process mapping", "bpmn"],
        "Product analytics": ["product analytics", "mixpanel", "amplitude"],
        "Risk management": ["risk management"],
        "MS Project": ["ms project", "microsoft project"],
    },
    "Marketing": {
        "SEO": ["seo", "search engine optimization", "search engine optimisation"],
        "SEM": ["sem", "google ads", "ppc", "paid search"],
        "Social media marketing": ["social media marketing", "smm", "social media"],
        "Content marketing": ["content marketing", "content writing", "copywriting", "content strategy"],
        "Email marketing": ["email marketing", "mailchimp", "email campaigns"],
        "Performance marketing": ["performance marketing", "paid marketing", "meta ads", "facebook ads"],
        "Marketing automation": ["marketing automation", "hubspot", "marketo"],
        "Brand management": ["brand management", "branding"],
        "Digital marketing": ["digital marketing", "online marketing"],
        "Market research": ["market research"],
    },
    "HR & People": {
        "Recruitment": ["recruitment", "recruiting", "talent acquisition", "sourcing", "hiring"],
        "Onboarding": ["onboarding", "induction"],
        "Payroll": ["payroll"],
        "HRIS": ["hris", "workday", "successfactors", "bamboohr"],
        "Employee relations": ["employee relations", "employee engagement"],
        "Performance management": ["performance management", "performance appraisal"],
        "Labour law": ["labour law", "labor law", "employment law", "statutory compliance"],
        "Compensation & benefits": ["compensation and benefits", "compensation & benefits", "c&b"],
        "Learning & development": ["learning and development", "learning & development", "l&d", "training and development"],
    },
    "Operations & Finance": {
        "Operations management": ["operations management", "operations"],
        "Supply chain": ["supply chain", "logistics", "procurement", "inventory management"],
        "Process improvement": ["process improvement", "lean", "six sigma", "kaizen"],
        "Vendor management": ["vendor management"],
        "ERP": ["erp", "sap", "oracle erp", "netsuite"],
        "Accounting": ["accounting", "bookkeeping", "tally", "quickbooks", "gst"],
        "Financial analysis": ["financial analysis", "financial modeling", "financial modelling", "fp&a", "financial forecasting"],
        "Customer service": ["customer service", "customer support"],
        "CRM": ["crm", "salesforce", "zoho crm"],
        "Sales": ["sales", "business development", "lead generation", "b2b sales", "inside sales"],
        "Account management": ["account management", "key account management"],
    },
    "Tools": {
        "Git": ["git", "github", "bitbucket", "version control"],
        "Microsoft Office": ["microsoft office", "ms office", "powerpoint", "word"],
        "Google Workspace": ["google workspace", "g suite", "google sheets"],
        "Notion": ["notion"],
        "Slack": ["slack"],
        "Asana": ["asana", "trello", "monday.com"],
    },
    "Soft skills": {
        "Communication": ["communication", "communication skills", "verbal and written"],
        "Leadership": ["leadership", "team lead", "people management", "mentoring"],
        "Problem solving": ["problem solving", "problem-solving", "analytical skills"],
        "Teamwork": ["teamwork", "collaboration", "team player"],
        "Time management": ["time management", "prioritization", "prioritisation"],
        "Negotiation": ["negotiation"],
        "Presentation": ["presentation skills", "presentations", "public speaking"],
        "Attention to detail": ["attention to detail", "detail-oriented", "detail oriented"],
    },
}

# Canonical skills that must match case-sensitively to avoid false positives.
CASE_SENSITIVE = {"C", "R", "Go"}
# Aliases that are case-sensitive inside otherwise case-insensitive skills
CASE_SENSITIVE_ALIASES = {"Go", "C", "R"}
# Aliases too generic to count without other evidence
WEAK_ALIASES = {"node", "word", "operations", "sales", "rest", "hiring", "social media", "ux", "ml", "ts", "js", "lambda", "containers", "spring", "sketch", "lean", "dns", "gitlab"}

SOFT_SKILL_CATEGORIES = {"Soft skills"}


def all_skills() -> dict[str, tuple[str, list[str]]]:
    """canonical -> (category, aliases)"""
    out: dict[str, tuple[str, list[str]]] = {}
    for cat, entries in SKILLS.items():
        for canon, aliases in entries.items():
            out[canon] = (cat, aliases)
    return out


# Role families used for role suggestions and title relevance.
# keywords: words that, when present in a job title, indicate the family.
ROLES: list[dict] = [
    {"title": "Frontend Developer", "family": "frontend", "keywords": ["frontend", "front-end", "front end", "ui developer", "ui engineer", "react developer", "angular developer", "vue developer", "web developer"],
     "skills": ["JavaScript", "TypeScript", "React", "HTML", "CSS", "Vue.js", "Angular", "Next.js", "Redux", "Responsive design"]},
    {"title": "React Developer", "family": "frontend", "keywords": ["react developer", "react engineer", "react.js developer", "reactjs developer"],
     "skills": ["React", "JavaScript", "TypeScript", "Redux", "Next.js", "HTML", "CSS"]},
    {"title": "Full Stack Developer", "family": "fullstack", "keywords": ["full stack", "full-stack", "fullstack", "mern", "mean stack"],
     "skills": ["JavaScript", "TypeScript", "React", "Node.js", "Express", "SQL", "MongoDB", "PostgreSQL", "REST APIs", "HTML", "CSS"]},
    {"title": "Backend Developer", "family": "backend", "keywords": ["backend", "back-end", "back end", "api developer", "server side"],
     "skills": ["Node.js", "Python", "Java", "Go", "SQL", "PostgreSQL", "REST APIs", "Microservices", "Docker", "Redis", "Django", "Spring Boot"]},
    {"title": "Software Engineer", "family": "software", "keywords": ["software engineer", "software developer", "sde", "programmer", "application developer", "developer", "engineer"],
     "skills": ["Python", "Java", "JavaScript", "C++", "Go", "SQL", "Git", "REST APIs", "Data modeling"]},
    {"title": "Mobile Developer", "family": "mobile", "keywords": ["android", "ios", "mobile developer", "mobile engineer", "flutter", "react native"],
     "skills": ["Kotlin", "Swift", "Android", "iOS", "Flutter", "React Native", "Dart"]},
    {"title": "Data Analyst", "family": "data_analysis", "keywords": ["data analyst", "business intelligence", "bi analyst", "reporting analyst", "analytics", "mis executive", "mis analyst"],
     "skills": ["SQL", "Excel", "Power BI", "Tableau", "Python", "Statistics", "Data visualization", "Pandas"]},
    {"title": "Data Scientist", "family": "data_science", "keywords": ["data scientist", "machine learning", "ml engineer", "ai engineer", "applied scientist", "research scientist"],
     "skills": ["Python", "Machine learning", "Statistics", "scikit-learn", "Pandas", "SQL", "Deep learning", "PyTorch", "TensorFlow", "NLP"]},
    {"title": "Data Engineer", "family": "data_engineering", "keywords": ["data engineer", "etl developer", "big data", "analytics engineer"],
     "skills": ["Python", "SQL", "ETL", "Apache Spark", "Airflow", "dbt", "Snowflake", "BigQuery", "AWS", "Kafka"]},
    {"title": "UI/UX Designer", "family": "design", "keywords": ["ui/ux", "ux designer", "ui designer", "product designer", "interaction designer", "visual designer", "ux researcher", "graphic designer"],
     "skills": ["Figma", "UI design", "UX design", "User research", "Wireframing", "Prototyping", "Design systems", "Adobe XD"]},
    {"title": "Product Manager", "family": "product", "keywords": ["product manager", "product owner", "apm", "associate product manager", "product lead"],
     "skills": ["Product management", "Agile", "Scrum", "Jira", "Stakeholder management", "Requirements gathering", "Product analytics", "SQL"]},
    {"title": "Business Analyst", "family": "business_analysis", "keywords": ["business analyst", "functional analyst", "systems analyst", "process analyst"],
     "skills": ["Business analysis", "Requirements gathering", "SQL", "Excel", "Stakeholder management", "Jira", "Power BI", "Agile"]},
    {"title": "QA Engineer", "family": "qa", "keywords": ["qa", "quality assurance", "test engineer", "tester", "sdet", "automation engineer", "quality engineer"],
     "skills": ["Manual testing", "Automated testing", "Selenium", "Cypress", "Playwright", "API testing", "Jira", "Java", "Python"]},
    {"title": "DevOps Engineer", "family": "devops", "keywords": ["devops", "site reliability", "sre", "platform engineer", "cloud engineer", "infrastructure engineer", "build engineer"],
     "skills": ["AWS", "Docker", "Kubernetes", "Terraform", "CI/CD", "Linux", "Jenkins", "Ansible", "Prometheus", "Bash"]},
    {"title": "Security Engineer", "family": "security", "keywords": ["security engineer", "security analyst", "cybersecurity", "soc analyst", "penetration tester"],
     "skills": ["Security", "Networking", "Linux", "Python", "AWS"]},
    {"title": "Digital Marketing Executive", "family": "marketing", "keywords": ["digital marketing", "marketing executive", "seo", "sem", "social media", "performance marketing", "growth marketer", "content marketing", "marketing specialist", "marketing manager"],
     "skills": ["Digital marketing", "SEO", "SEM", "Social media marketing", "Content marketing", "Google Analytics", "Email marketing", "Performance marketing"]},
    {"title": "Content Writer", "family": "content", "keywords": ["content writer", "copywriter", "technical writer", "content strategist", "editor"],
     "skills": ["Content marketing", "SEO", "Communication"]},
    {"title": "HR Executive", "family": "hr", "keywords": ["hr", "human resources", "recruiter", "talent acquisition", "people operations", "hrbp", "hr generalist", "people partner"],
     "skills": ["Recruitment", "Onboarding", "Payroll", "HRIS", "Employee relations", "Labour law", "Performance management", "Communication"]},
    {"title": "Operations Executive", "family": "operations", "keywords": ["operations executive", "operations manager", "operations associate", "operations analyst", "supply chain", "logistics", "procurement"],
     "skills": ["Operations management", "Process improvement", "Excel", "Vendor management", "Supply chain", "ERP", "Communication"]},
    {"title": "Project Coordinator", "family": "project", "keywords": ["project coordinator", "project manager", "program manager", "programme manager", "pmo", "delivery manager", "scrum master"],
     "skills": ["Project management", "Agile", "Scrum", "Jira", "Stakeholder management", "MS Project", "Risk management", "Communication"]},
    {"title": "Sales Executive", "family": "sales", "keywords": ["sales", "business development", "account executive", "bde", "inside sales", "account manager"],
     "skills": ["Sales", "CRM", "Negotiation", "Communication", "Account management"]},
    {"title": "Customer Success Manager", "family": "customer", "keywords": ["customer success", "customer support", "customer service", "support specialist", "client services"],
     "skills": ["Customer service", "CRM", "Communication", "Account management"]},
    {"title": "Financial Analyst", "family": "finance", "keywords": ["financial analyst", "accountant", "finance executive", "fp&a", "finance manager", "audit"],
     "skills": ["Financial analysis", "Accounting", "Excel", "ERP"]},
]

# Families that are close enough to give partial title credit to each other.
RELATED_FAMILIES = {
    "frontend": {"fullstack", "software", "mobile"},
    "fullstack": {"frontend", "backend", "software"},
    "backend": {"fullstack", "software", "devops", "data_engineering"},
    "software": {"frontend", "backend", "fullstack", "mobile", "devops", "qa"},
    "data_analysis": {"data_science", "business_analysis", "data_engineering"},
    "data_science": {"data_analysis", "data_engineering"},
    "data_engineering": {"data_science", "backend", "data_analysis"},
    "design": {"frontend", "product"},
    "product": {"business_analysis", "project", "design"},
    "business_analysis": {"product", "data_analysis", "project"},
    "project": {"product", "business_analysis", "operations"},
    "qa": {"software", "devops"},
    "devops": {"backend", "software", "security"},
    "marketing": {"content", "sales"},
    "content": {"marketing"},
    "hr": {"operations"},
    "operations": {"project", "hr", "customer"},
    "sales": {"marketing", "customer"},
    "customer": {"sales", "operations"},
    "finance": {"operations"},
    "security": {"devops"},
    "mobile": {"frontend", "software"},
}

SENIORITY_LEVELS = ["internship", "entry", "junior", "mid", "senior", "lead", "manager", "director", "executive"]

# ---------------------------------------------------------------- extended skill list (v0.3)
EXTRA_SKILLS: dict[str, dict[str, list[str]]] = {
    "Frontend": {
        "Bootstrap": ["bootstrap"], "Material UI": ["material ui", "material-ui", "mui"], "Chakra UI": ["chakra ui"], "Ant Design": ["ant design", "antd"],
        "Storybook": ["storybook"], "Babel": ["babel"], "ESLint": ["eslint"], "Zustand": ["zustand"], "React Query": ["react query", "tanstack query"],
        "Three.js": ["three.js", "threejs"], "D3.js": ["d3.js", "d3"], "Chart.js": ["chart.js"], "Framer Motion": ["framer motion"], "GSAP": ["gsap"],
        "Styled Components": ["styled-components", "styled components"], "Gatsby": ["gatsby"], "Remix": ["remix"], "Ionic": ["ionic"], "Electron": ["electron"],
        "WebSockets": ["websocket", "websockets", "socket.io"], "PWA": ["pwa", "progressive web app"], "SSR": ["server-side rendering", "ssr"],
    },
    "Backend": {
        "Prisma": ["prisma"], "Sequelize": ["sequelize"], "Mongoose": ["mongoose"], "Hibernate": ["hibernate", "jpa"], "Maven": ["maven"],
        "Gradle": ["gradle"], "OAuth": ["oauth", "oauth2"], "JWT": ["jwt", "json web token"], "Swagger": ["swagger", "openapi"], "Celery": ["celery"],
        "Firebase": ["firebase"], "Supabase": ["supabase"], "Strapi": ["strapi"], "Spring MVC": ["spring mvc"], "Go Gin": ["gin"], "Flutter": ["flutter"],
    },
    "Cloud & DevOps": {
        "Vercel": ["vercel"], "Netlify": ["netlify"], "Heroku": ["heroku"], "Azure DevOps": ["azure devops"], "CloudFormation": ["cloudformation"],
        "AWS EC2": ["ec2"], "AWS S3": ["s3"], "ArgoCD": ["argocd", "argo cd"], "Datadog": ["datadog"], "Splunk": ["splunk"], "ELK": ["elk stack", "kibana", "logstash"],
    },
    "Testing & QA": {
        "Mocha": ["mocha"], "Chai": ["chai"], "Vitest": ["vitest"], "React Testing Library": ["react testing library", "testing library"],
        "Enzyme": ["enzyme"], "Puppeteer": ["puppeteer"], "TestNG": ["testng"], "Cucumber": ["cucumber", "bdd"], "LoadRunner": ["loadrunner"],
    },
    "Data & Analytics": {
        "Matplotlib": ["matplotlib"], "Seaborn": ["seaborn"], "Plotly": ["plotly"], "Jupyter": ["jupyter", "jupyter notebook"], "SAS": ["sas"],
        "SPSS": ["spss"], "Stata": ["stata"], "Alteryx": ["alteryx"], "Qlik": ["qlik", "qlikview", "qlik sense"], "SSIS": ["ssis"], "SSRS": ["ssrs"],
        "Informatica": ["informatica"], "Talend": ["talend"], "Databricks": ["databricks"], "VBA": ["vba", "macros"], "Google BigQuery": ["bigquery"],
        "Data cleaning": ["data cleaning", "data wrangling"], "Data analysis": ["data analysis", "data analytics"], "Power Query": ["power query"],
        "DAX": ["dax"], "Excel dashboards": ["excel dashboards"], "Metabase": ["metabase"], "Superset": ["superset"],
    },
    "AI & ML": {
        "Hugging Face": ["hugging face", "huggingface", "transformers"], "LangChain": ["langchain"], "OpenCV": ["opencv"], "XGBoost": ["xgboost"],
        "LightGBM": ["lightgbm"], "Time series": ["time series", "forecasting models"], "Data mining": ["data mining"], "Predictive modeling": ["predictive modeling", "predictive modelling"],
    },
    "Design": {
        "Canva": ["canva"], "InVision": ["invision"], "Zeplin": ["zeplin"], "Framer": ["framer"], "Adobe After Effects": ["after effects"],
        "Adobe Premiere Pro": ["premiere pro"], "Adobe InDesign": ["indesign"], "Blender": ["blender"], "Miro": ["miro"], "Figjam": ["figjam"],
        "Typography": ["typography"], "Motion design": ["motion design", "motion graphics"], "Graphic design": ["graphic design"], "Branding design": ["brand identity"],
    },
    "Marketing": {
        "Google Tag Manager": ["google tag manager", "gtm"], "SEMrush": ["semrush"], "Ahrefs": ["ahrefs"], "Meta Business Suite": ["meta business suite", "facebook business manager"],
        "LinkedIn Ads": ["linkedin ads"], "WordPress": ["wordpress"], "Shopify": ["shopify"], "Webflow": ["webflow"], "Hootsuite": ["hootsuite"],
        "Buffer": ["buffer"], "Google Search Console": ["search console"], "Influencer marketing": ["influencer marketing"], "Affiliate marketing": ["affiliate marketing"],
        "CRO": ["conversion rate optimization", "cro"], "Copywriting": ["copywriting"], "Campaign management": ["campaign management"],
    },
    "HR & People": {
        "LinkedIn Recruiter": ["linkedin recruiter"], "Naukri RMS": ["naukri rms", "naukri"], "Zoho People": ["zoho people"], "Darwinbox": ["darwinbox"],
        "Keka": ["keka"], "Greenhouse ATS": ["greenhouse ats"], "ATS": ["applicant tracking system", "ats"], "Exit interviews": ["exit interviews"],
        "Employer branding": ["employer branding"], "HR policies": ["hr policies", "policy formulation"], "HR operations": ["hr operations"],
        "Campus recruitment": ["campus recruitment", "campus hiring"], "Screening": ["screening", "candidate screening"], "Interviewing": ["interviewing"],
    },
    "Operations & Finance": {
        "Tally ERP": ["tally erp", "tally prime"], "SAP FICO": ["sap fico", "fico"], "SAP MM": ["sap mm"], "Zoho Books": ["zoho books"],
        "Xero": ["xero"], "GST filing": ["gst filing", "gst returns"], "TDS": ["tds"], "Accounts payable": ["accounts payable"],
        "Accounts receivable": ["accounts receivable"], "Reconciliation": ["reconciliation", "bank reconciliation"], "MIS reporting": ["mis reporting", "mis"],
        "Inventory control": ["inventory control"], "Logistics planning": ["logistics planning"], "Quality control": ["quality control", "qc"],
        "Customer relationship": ["customer relationship"], "Cold calling": ["cold calling"], "Lead management": ["lead management"],
    },
    "Product & Project": {
        "Trello": ["trello"], "ClickUp": ["clickup"], "Monday.com": ["monday.com"], "Product strategy": ["product strategy"], "OKRs": ["okrs", "okr"],
        "PRD": ["prd", "product requirements"], "User journeys": ["user journeys", "customer journey"], "Wireframes": ["wireframe"],
    },
    "Tools": {
        "Postman": ["postman"], "VS Code": ["vs code", "vscode", "visual studio code"], "IntelliJ": ["intellij"], "npm": ["npm", "yarn", "pnpm"],
        "Linux shell": ["shell"], "Microsoft Teams": ["microsoft teams"], "Zoom": ["zoom"], "Google Analytics 4": ["ga4"],
    },
}


def _merge_extra() -> None:
    for cat, entries in EXTRA_SKILLS.items():
        target = SKILLS.setdefault(cat, {})
        for canon, aliases in entries.items():
            if canon in target:
                target[canon] = list(dict.fromkeys(target[canon] + aliases))
            elif not any(canon in v for v in SKILLS.values()):
                target[canon] = aliases


_merge_extra()
WEAK_ALIASES.update({"d3", "shell", "zoom", "buffer", "remix", "electron", "framer", "gin", "s3", "mis", "qc", "ats", "naukri", "tds",
                     "screening", "interviewing", "chai", "mocha", "enzyme", "flutter", "fico", "dax", "sas", "ssr", "gtm", "cro", "prd", "okr", "okrs"})
