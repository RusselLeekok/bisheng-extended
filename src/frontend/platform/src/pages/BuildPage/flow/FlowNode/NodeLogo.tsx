import { cname } from "@/components/bs-ui/utils";
import { BookOpenCheck, BookOpenTextIcon, Bot, Brain, Code2, FileDown, FileSearch, FileText, FlagTriangleRight, Hammer, Home, Keyboard, MessagesSquareIcon, Replace, Split, Plug, Shuffle, Tags } from "lucide-react";
export const Icons = {
    'start': Home,
    'input': Keyboard,
    'output': MessagesSquareIcon,
    'code': Code2,
    'variable_assign': Replace,
    'llm': Brain,
    'rag': BookOpenTextIcon,
    'qa_retriever': FileSearch,
    'agent': Bot,
    'end': FlagTriangleRight,
    'condition': Split,
    'question_classifier': Tags,
    'report': FileDown,
    'knowledge_retriever':BookOpenCheck,
    'custom_api_tool': Plug,
    'workflow_call': Shuffle,
    'file_parse': FileText
}
export const Colors = {
    'start': 'bg-[#FFD89A]',
    'input': 'bg-primary',
    'output': 'bg-primary',
    'code': 'bg-[#FFCABA]',
    'variable_assign': 'bg-[#BDECC8]',
    'llm': 'bg-[#D9D7FF]',
    'rag': 'bg-[#BBDBFF]',
    'qa_retriever': 'bg-[#B8EEDF]',
    'agent': 'bg-[#FFD89A]',
    'end': 'bg-red-400',
    'condition': 'bg-[#EDC9E9]',
    'question_classifier': 'bg-[#FBCFE8]',
    'report': 'bg-[#9CE4F4]',
    'knowledge_retriever':'bg-[#B8EEDF]',
    'custom_api_tool': 'bg-[#C7D2FE]',
    'workflow_call': 'bg-[#E9D5FF]',
    'file_parse': 'bg-[#FDE68A]'

}

export default function NodeLogo({ type, className = '', colorStr = '' }) {

    // tool special
    if (type === 'tool') {
        const keys = Object.keys(Colors)
        const _colorKey = keys[parseInt(colorStr.charCodeAt(0) + '', 16) % keys.length]
        return <div className={cname(`${Colors[_colorKey]} p-[5px] rounded-md dark:text-gray-600`, className)}><Hammer size={14} /></div>
    }

    const IconComp = Icons[type] || Hammer
    const color = Colors[type] || 'text-gray-950'
    return <div className={cname(`${color} dark:text-gray-600 ${['input', 'output'].includes(type) && 'text-[#fff] dark:text-[#fff]'} p-[5px] rounded-md`, className)}><IconComp size={14} /></div>
};
