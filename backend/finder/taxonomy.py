"""Study-programme taxonomy used by the filters, plus keyword vocabularies.

Keywords are matched on normalised text (lowercase, no accents, punctuation -> space),
so write them without accents. A trailing '*' is a prefix wildcard.
Edit this file to tune what each programme / track picks up.
"""

LEVELS = [
    {"id": "licence", "label": "Bachelor's (Licence, 3 years, LMD)"},
    {"id": "prep", "label": "Preparatory cycles"},
    {"id": "master", "label": "Master's programs"},
]

PROGRAMS = [
    # ---------------- Bachelor's (Licence) ----------------
    {
        "id": "lic-gbm", "level": "licence", "label": "Biomedical Engineering (GBM)",
        "keywords": ["genie biomedical", "biomedical engineering", "ingenierie biomedicale", "gbm"],
        "tracks": [
            {"id": "instrumentation", "label": "Biomedical Instrumentation",
             "keywords": ["instrumentation biomedicale", "biomedical instrumentation", "instrumentation medicale",
                          "maintenance biomedicale", "biomedical maintenance", "equipement* biomedica*",
                          "dispositif medica*", "dispositifs medicaux", "medical device*",                           "ecg", "dialyse", "electronique medicale"]},
            {"id": "imaging", "label": "Medical Imaging",
             "keywords": ["imagerie medicale", "medical imaging", "irm", "mri", "radiologie",
                          "radiology", "echographie", "ultrasound", "tomographie", "dicom"]},
            {"id": "embedded", "label": "Embedded Electronic Systems",
             "keywords": ["systemes electroniques embarques", "electronique embarquee", "embedded", "embarque*",
                          "fpga", "microcontroleur*", "microcontroller*", "stm32", "arduino", "firmware",
                          "vhdl", "pcb", "iot"]},
            {"id": "medinfo", "label": "Medical Computing",
             "keywords": ["informatique medicale", "medical informatics", "health informatics", "hl7", "fhir",
                          "telemedecine", "telemedicine", "e sante", "ehealth", "e health",
                          "dossier patient", "dossier medical", "systeme d information hospitalier"]},
        ],
    },
    {
        "id": "lic-btm", "level": "licence", "label": "Medical Biotechnology (BTM)",
        "keywords": ["biotechnologie medicale", "medical biotechnology", "btm", "biotechnolog*"],
        "tracks": [
            {"id": "diagnosis", "label": "Biomedical Diagnosis",
             "keywords": ["diagnostic biomedical", "biomedical diagnosis", "analyses medicales", "biologie medicale",
                          "pcr", "elisa", "immunologie", "microbiologie", "biologie moleculaire",
                          "molecular biology", "laboratoire d analyses"]},
            {"id": "bioproduction", "label": "Bio-production",
             "keywords": ["bioproduction", "bio production", "fermentation", "bioprocede*", "bioprocess*",
                          "bioreacteur*", "bioreactor*", "culture cellulaire", "cell culture",
                          "biomanufacturing", "vaccin*"]},
        ],
    },
    {
        "id": "lic-audio", "level": "licence", "label": "Hearing Aid Audiology (Auditory Prosthesis)",
        "keywords": ["audioprothes*", "audiolog*", "audiology", "hearing aid*", "prothese auditive",
                     "protheses auditives", "appareillage auditif", "auditory prosthesis", "audiometrie",
                     "audiometry"],
        "tracks": [],
    },
    # ---------------- Preparatory cycles ----------------
    {
        "id": "prep-bg", "level": "prep", "label": "Biology-Geology (BG) preparatory cycle",
        "keywords": ["biologie geologie", "prepa bg", "cycle preparatoire biologie", "biology geology",
                     "sciences de la vie"],
        "tracks": [],
    },
    {
        "id": "prep-gbm", "level": "prep", "label": "Integrated prep: Biomedical Engineering",
        "keywords": ["cycle preparatoire integre", "classe preparatoire integree", "integrated preparatory cycle",
                     "genie biomedical", "biomedical engineering"],
        "tracks": [],
    },
    {
        "id": "prep-btm", "level": "prep", "label": "Integrated prep: Health Biotechnology Engineering",
        "keywords": ["cycle preparatoire integre", "integrated preparatory cycle", "biotechnologie sante",
                     "health biotechnology", "genie biotechnologique", "ingenieur biotechnolog*"],
        "tracks": [],
    },
    # ---------------- Master's ----------------
    {
        "id": "mp-gbm", "level": "master", "label": "Professional Master: Biomedical Engineering (GBM)",
        "keywords": ["genie biomedical", "biomedical engineering", "ingenierie biomedicale", "gbm"],
        "tracks": [],
    },
    {
        "id": "mp-seeem", "level": "master",
        "label": "Professional Master: Embedded Electronic Systems & Medical Equipment (SEEEM)",
        "keywords": ["seeem", "systemes electroniques embarques", "embedded electronic systems",
                     "equipement* medica*", "medical equipment", "electronique embarquee", "systemes embarques"],
        "tracks": [],
    },
    {
        "id": "mp-biomis", "level": "master",
        "label": "Professional Master: Biotechnology, Management & Health Industries (BioMis)",
        "keywords": ["biomis", "industries de sante", "health industr*", "industrie pharmaceutique",
                     "pharmaceutical industry", "affaires reglementaires", "regulatory affairs",
                     "gmp", "iso 13485", "management de la sante"],
        "tracks": [],
    },
    {
        "id": "mr", "level": "master", "label": "Research Master",
        "keywords": ["master de recherche", "master recherche", "research master"],
        "tracks": [
            {"id": "radiophysics", "label": "Radiophysics",
             "keywords": ["radiophysique", "radiophysics", "radiotherapie", "radioprotection", "dosimetrie",
                          "dosimetry", "medecine nucleaire", "nuclear medicine", "physique medicale",
                          "medical physics"]},
            {"id": "biophysics", "label": "Biophysics & Biomedical Signals",
             "keywords": ["biophysique", "biophysics", "signaux biomedicaux", "biomedical signal*", "biosignal*",
                          "bio signal*", "eeg", "ecg", "emg", "traitement du signal", "signal processing"]},
            {"id": "imaging", "label": "Medical Imaging",
             "keywords": ["imagerie medicale", "medical imaging", "irm", "mri", "tomographie",
                          "segmentation", "radiologie", "radiology"]},
        ],
    },
]

# A posting must match at least one of these to count as biomedical-related at all.
BIOMED_CORE = [
    "biomedic*", "bio medic*", "medical device*", "dispositif medica*", "dispositifs medicaux",
    "equipement medical", "equipements medicaux", "medical equipment", "imagerie medicale", "medical imaging",
    "medical informatics", "health informatics", "informatique medicale", "telemedecine", "telemedicine",
    "biotechnolog*", "bioproduction", "bio production", "bioprocess*", "bioprocede*", "audioprothes*",
    "audiolog*", "hearing aid*", "radiophysique", "radiophysics", "biophysique", "biophysics",
    "medical physics", "physique medicale", "e sante", "ehealth", "e health", "radiologie", "radiology",
    "biomedical engineering", "genie clinique", "clinical engineering", "medtech", "healthtech",
    "donnees de sante", "donnees cliniques", "health data", "clinical data", "clinical cohort",
    "imagerie cerebrale", "brain mri", "brain computer interface", "electroencephalogra*",
    "bioinformati*", "bioinformatique", "genomique humaine", "human genomics", "biostatistic*",
    "cytometr*", "single cell rna", "pharmaceutic*", "sante numerique", "digital health",
]

INTERNSHIP_KEYWORDS = [
    "stage", "stages", "stagiaire*", "pfe", "pfa", "internship*", "intern", "interns", "trainee*",
    "traineeship*", "work placement", "praktikum", "stage d ete", "stage de fin d etudes", "تربص*",
]

# Level hints found in the posting text. "pfe" (end-of-studies project) is used by both Licence and Master.
LEVEL_KEYWORDS = {
    "licence": ["licence*", "bachelor*", "lmd", "undergraduate", "stage d ete", "stage d initiation",
                "stage de perfectionnement", "pfe", "projet de fin d etudes", "stage de fin d etudes",
                "3eme annee"],
    "prep": ["cycle preparatoire", "cycles preparatoires", "classe preparatoire", "classes preparatoires",
             "preparatory cycle", "prepa"],
    "master": ["master*", "mastere*", "msc", "m2", "pfe", "projet de fin d etudes", "stage de fin d etudes",
               "end of studies", "thesis", "memoire de fin d etudes"],
}

TUNISIA_PLACES = [
    "tunisie", "tunisia", "tunis", "sfax", "sousse", "monastir", "nabeul", "bizerte", "ariana", "ben arous",
    "manouba", "sidi thabet", "gabes", "kairouan", "mahdia", "gafsa", "tozeur", "medenine", "djerba",
    "hammamet", "la marsa", "charguia", "ghazela", "zaghouan", "beja", "jendouba", "kef", "siliana",
]


# Search phrase per programme / track (used to build the "Search on LinkedIn" link). Keys: "<programme>" or "<programme>.<track>".
SEARCH_TERMS = {
    "default": "biomédical",
    "lic-gbm": "génie biomédical", "lic-gbm.instrumentation": "instrumentation biomédicale",
    "lic-gbm.imaging": "imagerie médicale", "lic-gbm.embedded": "systèmes embarqués",
    "lic-gbm.medinfo": "informatique médicale",
    "lic-btm": "biotechnologie", "lic-btm.diagnosis": "diagnostic biomédical", "lic-btm.bioproduction": "bioproduction",
    "lic-audio": "audioprothèse", "prep-bg": "biologie géologie", "prep-gbm": "génie biomédical",
    "prep-btm": "biotechnologie santé", "mp-gbm": "génie biomédical", "mp-seeem": "systèmes embarqués équipements médicaux",
    "mp-biomis": "industries de santé", "mr": "biophysique", "mr.radiophysics": "radiophysique",
    "mr.biophysics": "signaux biomédicaux", "mr.imaging": "imagerie médicale",
}


# Skills students can filter by. Keywords follow the same rules as the programmes (no accents, '*' = prefix wildcard).
# A posting gets a skill when one of its keywords appears in the title or description. Edit freely.
SKILLS = [
    {"id": "python", "label": "Python", "group": "Programming", "keywords": ["python"]},
    {"id": "matlab", "label": "MATLAB / Simulink", "group": "Programming", "keywords": ["matlab", "simulink"]},
    {"id": "c-cpp", "label": "C / C++", "group": "Programming", "keywords": ["langage c", "embedded c", "c cpp", "cpp"]},
    {"id": "java", "label": "Java", "group": "Programming", "keywords": ["java", "spring boot"]},
    {"id": "web", "label": "Web (JavaScript, React, HTML)", "group": "Programming",
     "keywords": ["javascript", "react", "node js", "html css", "angular", "vue js", "flask", "django"]},
    {"id": "sql", "label": "SQL / databases", "group": "Programming", "keywords": ["sql", "base de donnees", "database*"]},
    {"id": "labview", "label": "LabVIEW", "group": "Programming", "keywords": ["labview"]},
    {"id": "microcontrollers", "label": "Microcontrollers (STM32, Arduino)", "group": "Electronics & embedded",
     "keywords": ["stm32", "arduino", "microcontroleur*", "microcontroller*", "raspberry", "esp32", "pic18", "arm cortex"]},
    {"id": "fpga", "label": "FPGA / VHDL / Verilog", "group": "Electronics & embedded", "keywords": ["fpga", "vhdl", "verilog"]},
    {"id": "pcb", "label": "PCB design (Altium, KiCad)", "group": "Electronics & embedded",
     "keywords": ["pcb", "altium", "kicad", "conception de cartes", "cartes electroniques", "proteus"]},
    {"id": "iot", "label": "IoT & communication (MQTT, LoRa, BLE)", "group": "Electronics & embedded",
     "keywords": ["iot", "internet des objets", "mqtt", "lora", "bluetooth", "zigbee"]},
    {"id": "ml", "label": "Machine learning / AI", "group": "Data & AI",
     "keywords": ["machine learning", "deep learning", "intelligence artificielle", "artificial intelligence",
                  "apprentissage automatique", "apprentissage profond", "tensorflow", "pytorch", "scikit"]},
    {"id": "data", "label": "Data analysis", "group": "Data & AI",
     "keywords": ["analyse de donnees", "data analysis", "data analyst", "data science", "power bi", "pandas", "statistique*"]},
    {"id": "image", "label": "Image processing", "group": "Imaging & signal",
     "keywords": ["traitement d image*", "image processing", "opencv", "vision par ordinateur", "computer vision",
                  "segmentation"]},
    {"id": "signal", "label": "Signal processing (ECG, EEG)", "group": "Imaging & signal",
     "keywords": ["traitement du signal", "signal processing", "ecg", "eeg", "emg", "biosignal*", "signaux biomedicaux"]},
    {"id": "dicom", "label": "DICOM / PACS / HL7 / FHIR", "group": "Imaging & signal",
     "keywords": ["dicom", "pacs", "hl7", "fhir"]},
    {"id": "regulation", "label": "Medical device regulation (ISO 13485, IEC 60601, MDR)", "group": "Medical devices & quality",
     "keywords": ["iso 13485", "iec 60601", "mdr", "marquage ce", "ce marking", "affaires reglementaires", "regulatory affairs",
                  "iec 62304", "fda"]},
    {"id": "quality", "label": "Quality (ISO 9001, GMP)", "group": "Medical devices & quality",
     "keywords": ["iso 9001", "gmp", "bpf", "assurance qualite", "quality assurance", "controle qualite", "quality control"]},
    {"id": "biomed-maint", "label": "Biomedical maintenance (GMAO)", "group": "Medical devices & quality",
     "keywords": ["gmao", "maintenance biomedicale", "biomedical maintenance", "maintenance preventive", "metrologie"]},
    {"id": "molecular", "label": "Molecular biology (PCR, ELISA)", "group": "Lab & biotech",
     "keywords": ["pcr", "elisa", "western blot", "biologie moleculaire", "molecular biology", "sequencage", "sequencing"]},
    {"id": "cell", "label": "Cell culture / bioprocess", "group": "Lab & biotech",
     "keywords": ["culture cellulaire", "cell culture", "bioreacteur*", "bioreactor*", "fermentation", "bioprocess*", "bioprocede*"]},
    {"id": "analytics", "label": "Analytical chemistry (HPLC, spectrometry)", "group": "Lab & biotech",
     "keywords": ["hplc", "chromatographie", "chromatography", "spectrometrie", "spectrometry", "spectroscopie"]},
    {"id": "bioinfo", "label": "Bioinformatics", "group": "Lab & biotech",
     "keywords": ["bioinformatique", "bioinformatics", "genomique", "genomics"]},
    {"id": "cad", "label": "CAD / mechanical design (SolidWorks)", "group": "Engineering tools",
     "keywords": ["solidworks", "catia", "autocad", "fusion 360", "conception mecanique", "mechanical design", "impression 3d", "3d printing"]},
    {"id": "project", "label": "Project management", "group": "Engineering tools",
     "keywords": ["gestion de projet", "project management", "agile", "scrum"]},
]
