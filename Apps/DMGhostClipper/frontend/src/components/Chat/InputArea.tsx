import React, { useEffect, useRef, useState } from "react";

interface InputAreaProps {
  sendMessage: (message: string) => Promise<void>;
  onCancelSend: () => void;
  isLoading?: boolean;
}

const InputArea: React.FC<InputAreaProps> = ({ sendMessage, onCancelSend, isLoading = false }) => {
  const [inputMessage, setInputMessage] = useState("");
  const [isExpanded, setIsExpanded] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (textarea) {
      const newHeight = Math.min(textarea.scrollHeight, 200);
      textarea.style.height = `${newHeight}px`;
      setIsExpanded(newHeight > 100);
    }
  }, [inputMessage]);

  const handleKeyDown: React.KeyboardEventHandler<HTMLTextAreaElement> = async (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!isLoading) {
        try {
          await sendMessage(inputMessage);
          setInputMessage("");
          setIsExpanded(false);
        } catch {
          onCancelSend();
        }
      } else {
        onCancelSend();
      }
    }
  };

  const handleChange: React.ChangeEventHandler<HTMLTextAreaElement> = (event) => {
    setInputMessage(event.target.value);
  };

  const handleSubmitMessage = async () => {
    if (!inputMessage.trim() || isLoading) return;
    await sendMessage(inputMessage);
    setInputMessage("");
    setIsExpanded(false);
  };

  const handleCancel = () => {
    if (inputMessage.trim()) {
      onCancelSend();
    } else {
      setIsExpanded(false);
    }
  };

  return (
    <div className="flex flex-col gap-2 w-full">
      <textarea
        ref={textareaRef}
        value={inputMessage}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        placeholder={isLoading ? "A aguardar resposta..." : "Escreve a tua mensagem aqui..."}
        disabled={isLoading}
        rows={isExpanded ? 4 : 2}
        className="flex-1 px-4 py-3 w-full resize-none rounded-md bg-muted/50 border border-input/40 text-sm focus:outline-none focus:border-ring transition-colors duration-200"
      />
      <div className="flex justify-between items-center gap-2">
        <button
          type="button"
          onClick={handleCancel}
          disabled={!inputMessage.trim() || isLoading}
          className="p-3 h-auto flex items-center justify-center rounded-md transition-all duration-200 hover:bg-muted/50 disabled:opacity-50 disabled:cursor-not-allowed group"
        >
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" className="w-5 h-5 text-muted-foreground group-hover:text-destructive transition-colors">
            <path fillRule="evenodd" d="M5.971 6.785A9.743 9.743 0 0112 4.5c2.91 0 5.586.92 7.687 2.588a9.743 9.743 0 01-2.117 1.799l.184 5.222A7.476 7.476 0 0119.63 21H12a7.477 7.477 0 01-4.473-1.494L7.126 5.406A9.743 9.743 0 015.971 6.785zm-.824 2.187l2.43 7.33a5.227 5.227 0 004.226 1.825h7.053a5.227 5.227 0 004.192-2.032l-.173-5.076A9.72 9.72 0 0112 12.5c-1.31 0-2.558.33-3.645.954l-2.49-7.5a5.217 5.217 0 00-.816 2.992z" clipRule="evenodd" />
          </svg>
        </button>
        <div className="flex items-center gap-2">
          {isLoading && (
            <div className="flex items-center gap-1 px-3 py-2 rounded-md text-xs font-medium bg-muted/70 border border-ring text-muted-foreground">
              <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" className="w-4 h-4 animate-spin">
                <path fillRule="evenodd" d="M12 3.75a.75.75 0 01.75.75v.75h.75a.75.75 0 010 1.5h-.75v.75a.75.75 0 01-1.5 0v-.75h-.75a.75.75 0 010-1.5h.75V4.5A.75.75 0 0112 3.75z" clipRule="evenodd" />
              </svg>
              A escrever resposta...
            </div>
          )}
          <button
            type="button"
            onClick={handleSubmitMessage}
            disabled={!inputMessage.trim() || isLoading}
            className={`flex-1 px-4 py-2 rounded-md font-medium text-sm transition-all duration-200 flex items-center justify-center gap-2 ${!inputMessage.trim() || isLoading ? "bg-muted/50 text-muted-foreground cursor-not-allowed" : "bg-primary text-primary-foreground hover:bg-primary/90 active:scale-[0.98]"}`}
          >
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" className="w-4 h-4">
              <path d="M3.478 2.405a.75.75 0 00-.926.94l2.432 7.905H13.5a.75.75 0 010 1.5H4.984l-2.432 7.905a.75.75 0 00.926.94 60.519 60.519 0 0018.445-8.916.75.75 0 000-1.498A59.543 59.543 0 003.478 2.405z" />
            </svg>
            Enviar
          </button>
        </div>
      </div>
    </div>
  );
};

export default InputArea;
