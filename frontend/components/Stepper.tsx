
import React from 'react';
import { AppStep } from '../types';
import { CheckCircleIcon, UploadCloudIcon, CodeBracketIcon, ClipboardIcon, FileCodeIcon } from './icons';

interface StepperProps {
  currentStep: AppStep;
  abapSkipped: boolean;
  onStepClick: (step: AppStep) => void;
  disabled?: boolean;
}

export const Stepper: React.FC<StepperProps> = ({ currentStep, abapSkipped, onStepClick, disabled = false }) => {
    const steps = [
        { id: AppStep.UPLOAD_STTM, label: 'Upload STTM', icon: UploadCloudIcon },
      //  { id: AppStep.UPLOAD_ABAP, label: 'Upload ABAP', icon: FileCodeIcon },
        { id: AppStep.PROCESSING, label: 'Generate SQL', icon: CodeBracketIcon },
        { id: AppStep.VIEW_SQL, label: 'View Result', icon: ClipboardIcon },
    ];

    return (
        <div className="w-full max-w-5xl mx-auto px-4 py-4">
            <div className="flex items-start justify-center">
                {steps.map((step, index) => {
                    const isCompleted = currentStep > step.id //|| (step.id === AppStep.UPLOAD_ABAP && abapSkipped && currentStep > step.id);
                    const isActive = currentStep === step.id;
                    
                    // Map existing state to new UI variables
                    const showOrange = isActive;
                    const showGreen = isCompleted;
                    
                    // Allow clicking previous steps if not disabled
                    const clickable = !disabled && step.id < currentStep;
                    
                    const Icon = isCompleted ? CheckCircleIcon : step.icon;
                    // The line following this step is filled if we have moved past this step
                    const isLineFilled = currentStep > step.id;

                    return (
                        <React.Fragment key={step.id}>
                            {/* Step Node */}
                            <div className="relative flex flex-col items-center group z-10">
                                <div
                                    onClick={() => clickable && onStepClick(step.id)}
                                    className={`
                                        w-12 h-12 rounded-full flex items-center justify-center
                                        border-2 transition-all duration-300
                                        ${clickable ? "cursor-pointer hover:scale-105 hover:shadow-md" : "cursor-default"}
                                        ${
                                        showOrange
                                            ? "bg-white border-orange-600 text-orange-600 shadow-sm"
                                            : showGreen
                                            ? "bg-green-600 border-green-600 text-white shadow-md"
                                            : "bg-white border-slate-200 text-slate-300"
                                        }
                                    `}
                                >
                                    <Icon className="w-5 h-5" />
                                </div>
                                
                                {/* Label */}
                                <div className="absolute top-14 w-32 text-center">
                                    <span
                                        className={`
                                        text-xs font-bold tracking-wide uppercase transition-colors duration-300
                                        ${
                                            showOrange
                                            ? "text-orange-600"
                                            : showGreen
                                            ? "text-green-700"
                                            : "text-slate-400"
                                        }
                                        `}
                                    >
                                        {step.label}
                                    </span>
                                </div>
                            </div>

                            {/* Connector Line */}
                            {index < steps.length - 1 && (
                                <div className="w-16 md:w-32 mx-2 h-12 flex items-center justify-center relative">
                                    {/* Background Dashed Line */}
                                    <div className="absolute w-full border-t-2 border-dashed border-slate-300"></div>

                                    {/* Foreground Solid Progress Line */}
                                    <div
                                        className={`absolute left-0 h-[2px] bg-green-500 transition-all duration-700 ease-out ${
                                            isLineFilled ? "w-full" : "w-0"
                                        }`}
                                    />
                                </div>
                            )}
                        </React.Fragment>
                    );
                })}
            </div>
        </div>
    );
};