export type Lang = "en" | "ta";

export const translations = {
  en: {
    brandName: "TraceGrid",
    brandSubtitle: "Cyber Intelligence & Patrolling System",
    prototypeNotice:
      "Independent Hackathon Prototype — Tamil Nadu Police Hackathon 2026–2027. Not an official government portal.",
    aiDisclaimer:
      "AI findings are investigative leads only and do not constitute final legal determinations.",
    groups: {
      main: "MAIN",
      intelligence: "INTELLIGENCE",
      records: "RECORDS",
      system: "SYSTEM",
    },
    nav: {
      overview: "Overview",
      complaints: "Complaints",
      investigate: "Investigations",
      indicators: "Indicators",
      clusters: "Intelligence Graph",
      payments: "Payment Intelligence",
      evidence: "Evidence Vault",
      reports: "Reports & Notices",
      monitoring: "Monitoring",
      verify: "Human Verification",
      settings: "Settings",
    },
    topbar: {
      searchPlaceholder: "Search complaints, domains, indicators...",
      connected: "Connected",
      connecting: "Connecting...",
      failed: "Connection failed",
      unavailable: "Data unavailable",
      demoActive: "Demo Data Loaded",
      loadDemo: "Load Demo Data",
      clearSession: "Clear Session",
      investigator: "Investigator Console",
      officerRole: "Cybercrime Analyst (Prototype)",
      language: "Language",
    },
    pages: {
      overview: {
        title: "Cyber Intelligence Overview",
        subtitle:
          "Monitor complaints, investigate suspicious digital indicators and review emerging connections.",
      },
      complaints: {
        title: "Complaint Management",
        subtitle:
          "Upload NCRP complaint CSV or Excel files, or record an individual complaint for indicator extraction.",
      },
      indicators: {
        title: "Indicator Extraction",
        subtitle:
          "Review digital identifiers extracted from complaints, grouped by type for fast investigation.",
      },
      investigate: {
        title: "Investigations & Website Analysis",
        subtitle:
          "Inspect suspicious websites, redirects, domain & infrastructure analysis, and threat status.",
      },
      clusters: {
        title: "Intelligence Graph",
        subtitle:
          "Explore potential links connecting complaints, domains, payment IDs, phone numbers and handles.",
      },
      payments: {
        title: "Payment Intelligence",
        subtitle:
          "Review publicly reported UPI IDs, QR code references and payment identifiers linked to complaints.",
      },
      evidence: {
        title: "Evidence Vault",
        subtitle:
          "Preserve original complaint records, URLs, timestamps and draft notice hashes separately from AI notes.",
      },
      reports: {
        title: "Reports & Notices",
        subtitle:
          "Prepare investigation summaries and draft Section 79(3)(b) IT Act notices for human approval.",
      },
      monitoring: {
        title: "Monitoring",
        subtitle:
          "Track monitored domains, run manual re-scans and review automated change alerts from the backend.",
      },
      verify: {
        title: "Human Verification",
        subtitle:
          "Review AI-generated investigative leads and record authoritative analyst verdicts.",
      },
      settings: {
        title: "Settings & Diagnostics",
        subtitle:
          "Inspect live risk-scoring weights, backend endpoint diagnostics and session storage.",
      },
    },
    status: {
      pending: "Pending Review",
      verified_fraud: "Confirmed",
      false_positive: "Benign / False Positive",
      needs_review: "Requires Further Examination",
    },
    common: {
      uploadComplaints: "Upload Complaint File",
      investigateWebsite: "Investigate Website",
      viewGraph: "View Intelligence Graph",
      generateReport: "Generate Report",
      reviewPending: "Review Pending Findings",
      copy: "Copy",
      copied: "Copied",
      viewDetails: "View Details",
      noData: "No records available yet",
      loading: "Loading...",
      refresh: "Refresh",
      exportCsv: "Export CSV",
      download: "Download",
      demoBadge: "Demo Dataset",
      liveBadge: "LIVE API",
    },
  },
  ta: {
    brandName: "TraceGrid",
    brandSubtitle: "சைபர் நுண்ணறிவு & ரோந்து அமைப்பு",
    prototypeNotice:
      "சுயாதீன ஹேக்கத்தான் மாதிரி — தமிழ்நாடு காவல் ஹேக்கத்தான் 2026–2027. இது அதிகாரப்பூர்வ அரசு தளம் அல்ல.",
    aiDisclaimer:
      "AI கண்டறிதல்கள் விசாரணைக்கான குறிப்புகள் மட்டுமே; இறுதி சட்டத் தீர்மானங்கள் அல்ல.",
    groups: {
      main: "முதன்மை",
      intelligence: "நுண்ணறிவு",
      records: "ஆவணங்கள்",
      system: "அமைப்பு",
    },
    nav: {
      overview: "மேலோட்டம்",
      complaints: "புகார்கள்",
      investigate: "விசாரணைகள்",
      indicators: "அடையாளக் குறியீடுகள்",
      clusters: "நுண்ணறிவு வரைபடம்",
      payments: "கட்டண நுண்ணறிவு",
      evidence: "ஆதாரப் பெட்டகம்",
      reports: "அறிக்கைகள் & அறிவிப்புகள்",
      monitoring: "கண்காணிப்பு",
      verify: "மனிதச் சரிபார்ப்பு",
      settings: "அமைப்புகள்",
    },
    topbar: {
      searchPlaceholder: "புகார்கள், டொமைன்கள், குறியீடுகளைத் தேடுக...",
      connected: "இணைக்கப்பட்டுள்ளது",
      connecting: "இணைக்கிறது...",
      failed: "இணைப்பு தோல்வி",
      unavailable: "தரவு கிடைக்கவில்லை",
      demoActive: "மாதிரி தரவு ஏற்றப்பட்டது",
      loadDemo: "மாதிரி தரவை ஏற்று",
      clearSession: "தரவை அழி",
      investigator: "விசாரணைப் பணியகம்",
      officerRole: "சைபர் குற்ற ஆய்வாளர் (மாதிரி)",
      language: "மொழி",
    },
    pages: {
      overview: {
        title: "சைபர் நுண்ணறிவு மேலோட்டம்",
        subtitle:
          "புகார்களைக் கண்காணிக்கவும், சந்தேகத்திற்குரிய டிஜிட்டல் குறியீடுகளை ஆராயவும் மற்றும் தொடர்புகளைப் பார்க்கவும்.",
      },
      complaints: {
        title: "புகார் மேலாண்மை",
        subtitle:
          "NCRP CSV/XLSX கோப்புகள் அல்லது தனிப்பட்ட புகார்களைப் பதிவேற்றி குறியீடுகளைப் பிரித்தெடுக்கவும்.",
      },
      indicators: {
        title: "அடையாளக் குறியீடு பிரித்தெடுத்தல்",
        subtitle:
          "புகார்களில் இருந்து பிரித்தெடுக்கப்பட்ட டிஜிட்டல் குறியீடுகளை வகை வாரியாகப் பார்க்கவும்.",
      },
      investigate: {
        title: "விசாரணைகள் & இணையதள ஆய்வு",
        subtitle:
          "இணையதளங்கள், வழிமாற்றங்கள், டொமைன் & உள்கட்டமைப்பு ஆய்வு மற்றும் அச்சுறுத்தல் நிலையை ஆராயவும்.",
      },
      clusters: {
        title: "நுண்ணறிவு வரைபடம்",
        subtitle:
          "புகார்கள், டொமைன்கள், கட்டண அடையாளங்கள் மற்றும் தொலைபேசி எண்களுக்கு இடையிலான தொடர்புகளைப் பார்க்கவும்.",
      },
      payments: {
        title: "கட்டண நுண்ணறிவு",
        subtitle:
          "பொதுவில் புகாரளிக்கப்பட்ட UPI ID-கள், QR குறியீடுகள் மற்றும் கட்டண அடையாளங்களை ஆராயவும்.",
      },
      evidence: {
        title: "ஆதாரப் பெட்டகம்",
        subtitle:
          "அசல் புகார் பதிவுகள், URL-கள், நேர முத்திரைகள் மற்றும் ஹேஷ் விவரங்களைப் பாதுகாத்துப் பார்க்கவும்.",
      },
      reports: {
        title: "அறிக்கைகள் & அறிவிப்புகள்",
        subtitle:
          "விசாரணை அறிக்கைகள் மற்றும் பிரிவு 79(3)(b) வரைவு அறிவிப்புகளை மனித ஒப்புதலுக்காக உருவாக்கவும்.",
      },
      monitoring: {
        title: "கண்காணிப்பு",
        subtitle:
          "கண்காணிக்கப்படும் டொமைன்கள், மறு-ஆய்வு மற்றும் தானியங்கி மாற்ற எச்சரிக்கைகளைப் பார்க்கவும்.",
      },
      verify: {
        title: "மனிதச் சரிபார்ப்பு",
        subtitle:
          "AI கண்டறிதல்களை ஆய்வு செய்து ஆய்வாளர் முடிவைப் பதிவு செய்யவும்.",
      },
      settings: {
        title: "அமைப்புகள் & கண்டறிதல்",
        subtitle:
          "அபாய மதிப்பெண் எடைகள், பின்னணி இணைப்பு நிலை மற்றும் சேமிப்பகத்தைக் காண்க.",
      },
    },
    status: {
      pending: "மதிப்பாய்வு நிலுவையில்",
      verified_fraud: "உறுதிப்படுத்தப்பட்டது",
      false_positive: "தீங்கற்றது / தவறான எச்சரிக்கை",
      needs_review: "மேலும் ஆய்வு தேவை",
    },
    common: {
      uploadComplaints: "புகார் கோப்பைப் பதிவேற்று",
      investigateWebsite: "இணையதளத்தை ஆராய்",
      viewGraph: "நுண்ணறிவு வரைபடம்",
      generateReport: "அறிக்கை உருவாக்கு",
      reviewPending: "நிலுவை முடிவுகளைப் பார்",
      copy: "நகலெடு",
      copied: "நகலெடுக்கப்பட்டது",
      viewDetails: "விவரங்கள்",
      noData: "தரவு இன்னும் இல்லை",
      loading: "ஏற்றுகிறது...",
      refresh: "புதுப்பி",
      exportCsv: "CSV ஏற்றுமதி",
      download: "பதிவிறக்கு",
      demoBadge: "மாதிரி தரவுத்தொகுப்பு",
      liveBadge: "நேரடி API",
    },
  },
} as const;

export function getTranslation(lang: Lang) {
  return translations[lang];
}
