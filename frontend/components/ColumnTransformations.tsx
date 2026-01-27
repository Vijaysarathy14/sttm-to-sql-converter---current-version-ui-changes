import React, { useState, useMemo } from 'react';
import backendService, { ColumnTransformation } from '../services/BackendService';
import { ChevronDownIcon, ChevronRightIcon, ArrowRightCircleIcon, CalculatorIcon, CodeBracketSquareIcon } from './icons';

interface ColumnTransformationsProps {
  transformations: ColumnTransformation[];
  onTransformationUpdate?: (index: number, field: keyof ColumnTransformation, value: any) => void;
  isEditable?: boolean;
  selectedSource: string;
  onSourceChange: (source: string) => void;
  sessionId: string; 
  onSqlUpdate: (newSql: string) => void;
}

const ColumnTransformations: React.FC<ColumnTransformationsProps> = ({
  transformations,
  onTransformationUpdate,
  isEditable = false,
  selectedSource,
  onSourceChange,
  sessionId,
  onSqlUpdate
}) => {
  const [expandedRows, setExpandedRows] = useState<Set<number>>(new Set());
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const toggleExpanded = (index: number) => {
    const newExpanded = new Set(expandedRows);
    if (newExpanded.has(index)) {
      newExpanded.delete(index);
    } else {
      newExpanded.add(index);
    }
    setExpandedRows(newExpanded);
  };

  // Get unique source names
  const sourceNames = useMemo(() => {
    return Array.from(new Set(transformations.map(t => t.sourceName).filter(Boolean))).sort();
  }, [transformations]);

  // Filter transformations and attach original index to ensure edits target correct item
  // Note: We no longer support 'All', so strict filtering is applied
  const filteredTransformations = useMemo(() => {
    return transformations
      .map((t, i) => ({ data: t, originalIndex: i }))
      .filter(({ data }) => data.sourceName === selectedSource);
  }, [transformations, selectedSource]);

  const handleSaveAllChanges = async () => {
        if (!sessionId) {
        alert("No active session found. Please re-generate SQL first.");
        return;
        }

        setIsSaving(true);
        try {
        // Filter current sheet transformations to send to backend
        const sheetTransformations = transformations.filter(t => t.sourceName === selectedSource);

        const result = await backendService.updateTransformations(
            sessionId,
            selectedSource,
            sheetTransformations
        );

        if (result.success) {
            onSqlUpdate(result.consolidated_sql);
            setEditingIndex(null);
        }
        } catch (err: any) {
        alert("Error updating SQL: " + err.message);
        } finally {
        setIsSaving(false);
        }
    };
  const getMappingTypeColor = (type: string) => {
    switch (type?.toUpperCase()) {
      case 'DIRECT':
        return 'bg-blue-100 text-blue-800';
      case 'FORMULA':
        return 'bg-green-100 text-green-800';
      case 'ROUTINE':
        return 'bg-purple-100 text-purple-800';
      case 'NO UPDATE':
        return 'bg-purple-100 text-red-800';
      case 'CONSTANT':
        return 'bg-orange-100 text-red-800';
      default:
        return 'bg-gray-100 text-gray-800';
    }
  };

  const getMappingTypeIcon = (type: string) => {
    switch (type?.toUpperCase()) {
      case 'DIRECT':
        return <ArrowRightCircleIcon className="w-5 h-5" />;
      case 'FORMULA':
        return <CalculatorIcon className="w-5 h-5" />;
      case 'ROUTINE':
        return <CodeBracketSquareIcon className="w-5 h-5" />;
      case 'NO_UPDATE':
        return <ArrowRightCircleIcon className="w-5 h-5" />;
      case 'CONSTANT':
        return <ArrowRightCircleIcon className="w-5 h-5" />;
      default:
        return <span className="text-sm">?</span>;
    }
  };

  const handleFieldChange = (index: number, field: keyof ColumnTransformation, value: any) => {
    if (onTransformationUpdate) {
      onTransformationUpdate(index, field, value);
    }
  };

  const handleSaveChanges = async () => {
    if (editingIndex === null) return;
    try {
        // 1. Call the service to update backend
        const result = await backendService.updateTransformations(
            sessionId, // Pass this from parent state
            selectedSource, 
            transformations // The current state of all transformations for this sheet
            );

        if (result.success) {
        // 2. Notify parent to refresh the SQL view
            if (onSqlUpdate) onSqlUpdate(result.consolidated_sql);
            setEditingIndex(null);
            }
        } catch (err) {
            alert("Error updating SQL: " + err.message);
    }
    };

  const renderField = (index: number, label: string, field: keyof ColumnTransformation, value: string = '', isTextArea: boolean = false) => (
    <div className="mb-4">
      <label className="block text-sm font-medium text-slate-700 mb-1">{label}:</label>
      {isEditable && editingIndex === index ? (
        isTextArea ? (
            <textarea
                value={value}
                onChange={(e) => handleFieldChange(index, field, e.target.value)}
                className="w-full p-2 border border-slate-300 rounded-md text-sm shadow-sm focus:ring-orange-500 focus:border-orange-500 font-mono bg-white text-black"
                rows={3}
            />
        ) : (
            <input
                type="text"
                value={value}
                onChange={(e) => handleFieldChange(index, field, e.target.value)}
                className="w-full p-2 border border-slate-300 rounded-md text-sm shadow-sm focus:ring-orange-500 focus:border-orange-500 font-mono bg-white text-black"
            />
        )
      ) : (
        <div className="p-2 bg-slate-100 rounded text-sm text-slate-800 border border-slate-200 min-h-[2.5rem] whitespace-pre-wrap break-words font-mono">
            {value || <span className="text-slate-400 italic">N/A</span>}
        </div>
      )}
    </div>
  );

  if (transformations.length === 0) {
    return (
      <div className="bg-white rounded-lg shadow-md border border-slate-200 p-8 text-center">
        <div className="text-slate-400 mb-2">📋</div>
        <div className="text-slate-600">No column transformations available</div>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-lg shadow-md border border-slate-200 overflow-hidden">
      {/* Header */}
      <div className="bg-slate-50 px-6 py-4 border-b border-slate-200 flex flex-col sm:flex-row sm:justify-between sm:items-end gap-4">
        <div>
          <h3 className="text-lg font-semibold text-slate-800 mb-1">
            Column Transformations
          </h3>
          <p className="text-sm text-slate-600">
            {transformations.length} columns transformed from STTM mapping
          </p>
        </div>
        
        {/* Source Name Dropdown - Now 'Select Sheet' */}
        {sourceNames.length > 0 && (
          <div className="flex flex-col sm:flex-row sm:items-center gap-2">
            <label htmlFor="source-filter" className="text-sm font-medium text-slate-700 whitespace-nowrap">Select Sheet:</label>
            <div className="relative">
              <select
                id="source-filter"
                value={selectedSource}
                onChange={(e) => onSourceChange(e.target.value)}
                className="appearance-none block w-full sm:w-48 pl-3 pr-10 py-2 text-base border-slate-300 focus:outline-none focus:ring-orange-500 focus:border-orange-500 sm:text-sm rounded-md border bg-white text-slate-700"
              >
                {/* Removed 'All' option to force sheet selection */}
                {sourceNames.map((name: any) => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>
              <div className="pointer-events-none absolute inset-y-0 right-0 flex items-center px-2 text-slate-500">
                <ChevronDownIcon className="h-4 w-4" />
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead className="bg-slate-100">
            <tr>
              <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider w-8"></th>
              <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Target Column
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Mapping Type
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                SQL Expression
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Dependencies
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200">
            {filteredTransformations.length === 0 ? (
               <tr>
                 <td colSpan={5} className="px-6 py-8 text-center text-slate-500 text-sm">
                   {sourceNames.length > 0 
                     ? <span>No transformations found for sheet: <span className="font-medium text-slate-700">{selectedSource}</span></span>
                     : <span>No sheets found.</span>
                   }
                 </td>
               </tr>
            ) : (
              filteredTransformations.map(({ data: transformation, originalIndex: index }) => (
              <React.Fragment key={index}>
                <tr className="hover:bg-slate-50">
                  <td className="px-6 py-4">
                    <button
                      onClick={() => toggleExpanded(index)}
                      className="text-slate-400 hover:text-slate-600 focus:outline-none"
                    >
                      {expandedRows.has(index) ? (
                        <ChevronDownIcon className="w-4 h-4" />
                      ) : (
                        <ChevronRightIcon className="w-4 h-4" />
                      )}
                    </button>
                  </td>
                  <td className="px-6 py-4">
                    <div className="font-medium text-slate-900 text-sm">
                      {transformation.columnName}
                    </div>
                  </td>
                  <td className="px-6 py-4">
                    <div className="flex items-center space-x-2">
                      <span className={getMappingTypeColor(transformation.mappingType).replace('bg-', 'text-').split(' ')[1]}>
                        {getMappingTypeIcon(transformation.mappingType)}
                      </span>
                      <span
                        className={`inline-flex px-2 py-1 text-xs font-semibold rounded-full ${getMappingTypeColor(
                          transformation.mappingType
                        )}`}
                      >
                        {transformation.mappingType || 'UNKNOWN'}
                      </span>
                    </div>
                  </td>
                  <td className="px-6 py-4">
                    <div className="font-mono text-sm text-slate-700 bg-slate-100 px-2 py-1 rounded max-w-md truncate">
                      {transformation.expression}
                    </div>
                  </td>
                  <td className="px-6 py-4">
                    <div className="flex flex-wrap gap-1">
                      {transformation.dependencies.slice(0, 2).map((dep, depIndex) => (
                        <span
                          key={depIndex}
                          className="inline-flex px-2 py-1 text-xs bg-orange-100 text-orange-800 rounded"
                        >
                          {dep}
                        </span>
                      ))}
                      {transformation.dependencies.length > 2 && (
                        <span className="inline-flex px-2 py-1 text-xs bg-slate-100 text-slate-600 rounded">
                          +{transformation.dependencies.length - 2} more
                        </span>
                      )}
                    </div>
                  </td>
                </tr>

                {/* Expanded row */}
                {expandedRows.has(index) && (
                  <tr className="bg-slate-50">
                    <td colSpan={5} className="px-6 py-4 border-t border-slate-100 border-b border-slate-200">
                      <div className="relative">
                        {/* Edit Controls - Relative Flex Header */}
                        {isEditable && (
                            <div className="flex justify-end mb-2">
                              {editingIndex === index ? (
                                    <span className="text-xs font-semibold text-orange-600 animate-pulse">
                                            Currently Editing
                                        </span>
//                                   <button
//                                       onClick = {handleSaveChanges}
//                                       className="px-3 py-1.5 text-xs font-medium bg-orange-500 text-white rounded-md hover:bg-orange-600 shadow-sm transition-all"
//                                   >
//                                       Save Changes
//                                   </button>
                              ) : (
                                  <button
                                      onClick={() => setEditingIndex(index)}
                                      className="flex items-center px-3 py-1.5 text-xs font-medium bg-gray-100 text-gray-700 border border-gray-300 rounded-md hover:bg-gray-200 transition-all shadow-sm"
                                  >
                                      <span className="mr-1 text-orange-500">✎</span>
                                      Edit Details
                                  </button>
                              )}
                           </div>
                        )}

                        <div className="space-y-6">
                            {/* Primary Details */}
                            <div className="grid grid-cols-1 gap-4">
                                {renderField(index, "Full SQL Expression", "expression", transformation.expression, true)}
                            </div>

                            {/* Additional Details Grid */}
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-2">
                                {renderField(index, "Routine/Formula Logic", "routineLogic", transformation.routineLogic, true)}
                                {renderField(index, "Lookup Table Name", "lookupTableName", transformation.lookupTableName, false)}
                                {renderField(index, "Joining Condition", "joiningCondition", transformation.joiningCondition, true)}
                                {renderField(index, "Filter Condition", "filterCondition", transformation.filterCondition, true)}
                            </div>

                            <div className="grid grid-cols-1">
                                {renderField(index, "Transformed Logic", "transformedLogic", transformation.transformedLogic, true)}
                            </div>

                            {/* Dependencies & Type (Editable now) */}
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 pt-4 border-t border-slate-200">
                                <div>
                                    <label className="block text-sm font-medium text-slate-700 mb-2">
                                        Dependencies:
                                    </label>
                                    {isEditable && editingIndex === index ? (
                                        <div className="space-y-1">
                                            <input 
                                                type="text" 
                                                className="bg-white text-black w-full p-2 border border-slate-300 rounded-md text-sm shadow-sm focus:ring-orange-500 focus:border-orange-500 font-mono"
                                                defaultValue={transformation.dependencies.join(', ')}
                                                placeholder="Table1, Column2 (comma separated)"
                                                onChange={(e) => handleFieldChange(index, 'dependencies', e.target.value.split(',').map(s => s.trim()).filter(s => s))}
                                            />
                                            <p className="text-xs text-slate-500">Separate values with commas</p>
                                        </div>
                                    ) : (
                                        <div className="flex flex-wrap gap-2">
                                            {transformation.dependencies.length > 0 ? (
                                                transformation.dependencies.map((dep, depIndex) => (
                                                    <span
                                                    key={depIndex}
                                                    className="bg-white text-black inline-flex px-3 py-1 text-sm bg-orange-100 text-orange-800 rounded-md border border-orange-200"
                                                    >
                                                    {dep}
                                                    </span>
                                                ))
                                            ) : (
                                                <span className="text-sm text-slate-500 italic">No dependencies</span>
                                            )}
                                        </div>
                                    )}
                                </div>
                                
                                <div>
                                    <label className="block text-sm font-medium text-slate-700 mb-1">
                                        Transformation Type:
                                    </label>
                                    {isEditable && editingIndex === index ? (
                                        <select
                                            className="bg-white text-black w-full p-2 border border-slate-300 rounded-md text-sm shadow-sm focus:ring-orange-500 focus:border-orange-500 bg-white"
                                            value={transformation.mappingType}
                                            onChange={(e) => handleFieldChange(index, 'mappingType', e.target.value)}
                                        >
                                            <option value="DIRECT">DIRECT</option>
                                            <option value="FORMULA">FORMULA</option>
                                            <option value="ROUTINE">ROUTINE</option>
                                            <option value="NO UPDATE">NO_UPDATE</option>
                                            <option value="CONSTANT">CONSTANT</option>
                                        </select>
                                    ) : (
                                        <div className="text-sm text-slate-600 bg-white text-black ">
                                            {transformation.mappingType === 'DIRECT' &&
                                            'Direct field mapping - Simple one-to-one field copy'}
                                            {transformation.mappingType === 'FORMULA' &&
                                            'Formula-based transformation - Uses SQL functions and expressions'}
                                            {transformation.mappingType === 'ROUTINE' &&
                                            'ABAP routine conversion - Complex business logic converted to SQL'}
                                            {transformation.mappingType === 'NO_UPDATE' &&
                                            'Direct field mapping - Simple one-to-one field copy'}
                                            {transformation.mappingType === 'CONSTANT' &&
                                            'Direct field mapping - Simple one-to-one field copy'}
                                            {!['DIRECT', 'FORMULA', 'ROUTINE', 'NO_UPDATE', 'CONSTANT'].includes(transformation.mappingType) &&
                                            'Unknown transformation type'}
                                        </div>
                                    )}
                                </div>
                            </div>
                        </div>
                      </div>
                    </td>
                  </tr>
                )}
              </React.Fragment>
            )))}
          </tbody>
        </table>
      </div>

      {/* Footer */}
{/* Updated Footer with Save All Logic */}
<div className="sticky bottom-0 bg-slate-50 px-6 py-4 border-t border-slate-200 flex flex-col sm:flex-row justify-between items-center gap-4 z-20 shadow-[0_-10px_15px_-3px_rgba(0,0,0,0.05)]">
  
  {/* Stats Display (Left Side) */}
  <div className="flex items-center space-x-6 text-sm text-slate-600">
    <div className="flex items-center">
      <span className="w-3 h-3 rounded-full bg-blue-500 mr-2"></span>
      <span>{filteredTransformations.filter(({data: t}) => t.mappingType === 'DIRECT').length} Direct</span>
    </div>
    <div className="flex items-center">
      <span className="w-3 h-3 rounded-full bg-green-500 mr-2"></span>
      <span>{filteredTransformations.filter(({data: t}) => t.mappingType === 'FORMULA').length} Formula</span>
    </div>
    <div className="flex items-center">
      <span className="w-3 h-3 rounded-full bg-purple-500 mr-2"></span>
      <span>{filteredTransformations.filter(({data: t}) => t.mappingType === 'ROUTINE').length} Routine</span>
    </div>
    <div className="flex items-center">
      <span className="w-3 h-3 rounded-full bg-red-500 mr-2"></span>
      <span>{filteredTransformations.filter(({data: t}) => t.mappingType === 'NO_UPDATE').length} No_Update</span>
    </div>
    <div className="flex items-center">
      <span className="w-3 h-3 rounded-full bg-orange-500 mr-2"></span>
      <span>{filteredTransformations.filter(({data: t}) => t.mappingType === 'CONSTANT').length} CONSTANT</span>
    </div>
  </div>

  {/* Main Action (Right Side) */}
  {isEditable && (
    <div className="flex items-center space-x-4">
      {editingIndex !== null && (
        <span className="hidden lg:block text-xs font-medium text-orange-600 italic">
          ⚠️ You have unsaved changes in the sheet.
        </span>
      )}
      <button
        type="button"
        onClick={handleSaveAllChanges}
        disabled={isSaving}
        className="inline-flex items-center justify-center bg-orange-600 text-white font-bold py-2.5 px-10 rounded-lg hover:bg-orange-700 transition-all shadow-md disabled:bg-slate-400 disabled:cursor-not-allowed min-w-[280px]"
      >
        {isSaving ? (
          <>
            <svg className="animate-spin -ml-1 mr-3 h-5 w-5 text-white" fill="none" viewBox="0 0 24 24">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
            </svg>
            Updating SQL
          </>
        ) : (
          'Save Changes'
        )}
      </button>
    </div>
  )}
</div>
      
    </div>
  );
};
export default ColumnTransformations;
