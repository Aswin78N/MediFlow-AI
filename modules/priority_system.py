
# MEDIFLOW AI - SMART PATIENT PRIORITY SYSTEM

def assess_patient_priority(symptoms):

    symptoms = symptoms.lower().strip()

    # HIGH PRIORITY WARNING SIGNS
    high_priority = [
        "chest pain",
        "difficulty breathing",
        "severe bleeding",
        "unconscious",
        "seizure",
        "stroke symptoms"
    ]

    # MEDIUM PRIORITY SYMPTOMS
    medium_priority = [
        "high fever",
        "severe headache",
        "vomiting",
        "abdominal pain",
        "dizziness",
        "persistent cough"
    ]

    # HIGH PRIORITY CHECK
    for symptom in high_priority:
        if symptom in symptoms:
            return {
                "priority": "HIGH",
                "message": "Urgent clinical assessment required.",
                "color": "red"
            }

    # MEDIUM PRIORITY CHECK
    for symptom in medium_priority:
        if symptom in symptoms:
            return {
                "priority": "MEDIUM",
                "message": "Timely clinical assessment recommended.",
                "color": "orange"
            }

    # LOW PRIORITY
    return {
        "priority": "LOW",
        "message": "Routine clinical review may be appropriate.",
        "color": "green"
    }


# TEST THE PRIORITY SYSTEM
if __name__ == "__main__":

    test_symptoms = [
        "chest pain",
        "high fever",
        "mild cold"
    ]

    for symptom in test_symptoms:

        result = assess_patient_priority(symptom)

        print("\nSymptoms:", symptom)
        print("Priority:", result["priority"])
        print("Message:", result["message"])
