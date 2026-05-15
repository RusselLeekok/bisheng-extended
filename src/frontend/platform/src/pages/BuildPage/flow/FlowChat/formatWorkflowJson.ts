const isContainerText = (value: string) => {
    const text = value.trim();
    return (text.startsWith('[') && text.endsWith(']')) || (text.startsWith('{') && text.endsWith('}'));
};

const escapeJsonString = (value: string) => value
    .replace(/\\/g, '\\\\')
    .replace(/"/g, '\\"')
    .replace(/\n/g, '\\n')
    .replace(/\r/g, '\\r')
    .replace(/\t/g, '\\t');

const replacePythonConstants = (value: string) => {
    let result = '';
    let index = 0;
    let inString = false;
    while (index < value.length) {
        const char = value[index];
        if (char === '"' && value[index - 1] !== '\\') {
            inString = !inString;
            result += char;
            index += 1;
            continue;
        }
        if (!inString && value.slice(index, index + 4) === 'None') {
            result += 'null';
            index += 4;
            continue;
        }
        if (!inString && value.slice(index, index + 4) === 'True') {
            result += 'true';
            index += 4;
            continue;
        }
        if (!inString && value.slice(index, index + 5) === 'False') {
            result += 'false';
            index += 5;
            continue;
        }
        result += char;
        index += 1;
    }
    return result;
};

const convertPythonLiteralToJson = (value: string) => {
    let result = '';
    let index = 0;
    while (index < value.length) {
        const char = value[index];
        if (char !== "'") {
            result += char;
            index += 1;
            continue;
        }

        index += 1;
        let stringValue = '';
        while (index < value.length) {
            const current = value[index];
            if (current === '\\') {
                const next = value[index + 1];
                if (next === undefined) {
                    stringValue += current;
                    index += 1;
                    continue;
                }
                stringValue += next === "'" ? "'" : `${current}${next}`;
                index += 2;
                continue;
            }
            if (current === "'") {
                index += 1;
                break;
            }
            stringValue += current;
            index += 1;
        }

        result += `"${escapeJsonString(stringValue)}"`;
    }

    return replacePythonConstants(result);
};

export const formatWorkflowJsonPreview = (message: string) => {
    if (!message || !isContainerText(message)) return message;

    const text = message.trim();
    const candidates = [text, convertPythonLiteralToJson(text)];

    for (const candidate of candidates) {
        try {
            const parsed = JSON.parse(candidate);
            if (!Array.isArray(parsed) && (parsed === null || typeof parsed !== 'object')) {
                return message;
            }
            return `\`\`\`json\n${JSON.stringify(parsed, null, 2)}\n\`\`\``;
        } catch (error) {
            // Try the next compatible representation.
        }
    }

    return message;
};
