
export enum AppStep {
  UPLOAD_STTM = 1,
//  UPLOAD_ABAP = 2,
  PROCESSING = 2,
  VIEW_SQL = 3,
}

export interface STTMFile {
  name: string;
  content: string;
}

export interface ABAPFile {
  name: string;
  content: string;
}

export interface ColumnExpression {
  columnName: string;
  expression: string;
}

export interface SqlGenerationResult {
  finalSql: string;
  columnExpressions: ColumnExpression[];
}
