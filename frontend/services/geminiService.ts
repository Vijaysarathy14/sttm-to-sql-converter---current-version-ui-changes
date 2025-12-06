
import { GoogleGenAI, Type } from "@google/genai";
import { ABAPFile, STTMFile, SqlGenerationResult } from '../types';

const API_KEY = process.env.API_KEY;

if (!API_KEY) {
  // In a real app, you might want to handle this more gracefully.
  // For this context, we assume the key is present.
  console.warn("API_KEY environment variable not set.");
}

const ai = new GoogleGenAI({ apiKey: API_KEY! });

/**
 * Agent 1: Analyzes the STTM CSV to find required ABAP routines.
 */
export const analyzeSttmForAbapRoutines = async (sttmFile: STTMFile): Promise<string[]> => {
  try {
    const response = await ai.models.generateContent({
      model: "gemini-2.5-flash",
      contents: `You are an expert SAP BW data engineer. Analyze this Source-to-Target Mapping (STTM) CSV file content. Your task is to identify all mappings that refer to an ABAP routine for transformation. Return a JSON array containing the names of these ABAP routines. If no ABAP routines are found, return an empty array.
      
      STTM Content:
      ---
      ${sttmFile.content}
      ---
      `,
      config: {
        responseMimeType: "application/json",
        responseSchema: {
          type: Type.OBJECT,
          properties: {
            routines: {
              type: Type.ARRAY,
              items: { type: Type.STRING }
            }
          }
        }
      }
    });

    const jsonResponse = JSON.parse(response.text);
    return jsonResponse.routines || [];
  } catch (error) {
    console.error("Error analyzing STTM file:", error);
    throw new Error("Failed to analyze STTM file. Please check the file format and try again.");
  }
};


/**
 * Agent 2: Generates the SQL script from STTM and ABAP files.
 */
export const generateSql = async (sttmFile: STTMFile, abapFiles: ABAPFile[]): Promise<SqlGenerationResult> => {
  let abapContent = "No ABAP routines provided.";

  if (abapFiles.length > 0) {
    abapContent = abapFiles.map(file => `
--- ABAP Routine: ${file.name} ---
\`\`\`abap
${file.content}
\`\`\`
    `).join('\n');
  }

  const prompt = `You are a multi-agent system specialized in migrating SAP BW logic to SQL. You will be given a Source-to-Target Mapping (STTM) in CSV format and the corresponding ABAP routines. Your task is to convert this entire logic into a single, consolidated, and executable SQL script (T-SQL dialect).

### Instructions:
1.  **Direct Mappings**: Translate one-to-one field mappings directly.
2.  **Formulas**: Convert formula-based transformations into equivalent SQL expressions in the SELECT clause.
3.  **ABAP Routines**: Analyze the provided ABAP routines. Translate their logic into SQL, preferably using CASE statements or other inline SQL constructs. Avoid UDFs unless absolutely necessary for reusability.
4.  **Consolidation**: Combine all logic into a single final SELECT statement. Assume the source data is in a table named \`SOURCE_TABLE\`.
5.  **Clarity**: Add comments (\`--\`) to the SQL code to explain complex transformations, especially those derived from ABAP routines.
6.  **Formatting**: Ensure the final SQL is well-formatted and readable.

### Output Format:
Return your response as a single JSON object with the following structure. Do not include any other text or markdown formatting.
{
  "finalSql": "The complete, well-formatted T-SQL script as a single string.",
  "columnExpressions": [
    {
      "columnName": "TARGET_COLUMN_1",
      "expression": "SOURCE_TABLE.SOURCE_COLUMN_1"
    },
    {
      "columnName": "TARGET_COLUMN_2",
      "expression": "CASE WHEN SOURCE_TABLE.FLAG = 'X' THEN 1 ELSE 0 END"
    }
  ]
}

### Input Data:

**1. STTM CSV Content:**
\`\`\`csv
${sttmFile.content}
\`\`\`

**2. ABAP Routines:**
${abapContent}

---

Generate the final JSON output now.
`;

  try {
    const response = await ai.models.generateContent({
        model: "gemini-2.5-pro",
        contents: prompt,
        config: {
            responseMimeType: "application/json",
            responseSchema: {
                type: Type.OBJECT,
                properties: {
                    finalSql: { type: Type.STRING },
                    columnExpressions: {
                        type: Type.ARRAY,
                        items: {
                            type: Type.OBJECT,
                            properties: {
                                columnName: { type: Type.STRING },
                                expression: { type: Type.STRING },
                            },
                            required: ["columnName", "expression"]
                        }
                    }
                },
                required: ["finalSql", "columnExpressions"]
            }
        }
    });
    const result = JSON.parse(response.text);
    return result as SqlGenerationResult;
  } catch (error) {
    console.error("Error generating SQL:", error);
    throw new Error("Failed to generate SQL. The model may be unavailable or the request was invalid.");
  }
};
