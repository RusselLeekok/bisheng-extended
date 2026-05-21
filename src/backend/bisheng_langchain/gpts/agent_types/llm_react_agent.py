import re
import operator
import json
from typing import Annotated, Sequence, TypedDict, Union

from bisheng_langchain.gpts.prompts.react_agent_prompt import react_agent_prompt
from langchain.agents.format_scratchpad import format_log_to_str
from langchain.agents.output_parsers.json import JSONAgentOutputParser
from langchain.tools import BaseTool
from langchain.tools.render import render_text_description_and_args
from langchain_core.utils.json import parse_json_markdown
from langchain_core.agents import AgentAction, AgentFinish
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models import LanguageModelLike
from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnablePassthrough
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.utils.runnable import RunnableCallable


class LenientJSONAgentOutputParser(JSONAgentOutputParser):
    """Treat plain model text as a final answer when ReAct JSON parsing fails."""

    @staticmethod
    def _parse_response(response, text: str) -> Union[AgentAction, AgentFinish]:
        if isinstance(response, list):
            response = response[0]
        if response["action"] == "Final Answer":
            return AgentFinish({"output": response["action_input"]}, text)
        action_input = response.get("action_input", {})
        if action_input is None:
            action_input = {}
        return AgentAction(response["action"], action_input, text)

    @classmethod
    def _parse_json_with_repaired_backslashes(cls, text: str) -> Union[AgentAction, AgentFinish]:
        # Some models emit JSON-shaped ReAct output with LaTeX like $\log n$.
        # In JSON strings, \l is an invalid escape, so repair non-JSON backslashes.
        repaired = re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', text)
        response = parse_json_markdown(repaired)
        if response is None:
            response = cls._parse_loose_json_action(text)
        return cls._parse_response(response, text)

    @staticmethod
    def _parse_loose_json_action(text: str) -> dict:
        """Parse common malformed ReAct JSON emitted by local models.

        Some models put raw multi-line Python code inside a JSON string instead
        of escaping newlines. That is invalid JSON, but the action/action_input
        shape is still recoverable.
        """
        action_match = re.search(r'["\']action["\']\s*:\s*["\']([^"\']+)["\']', text)
        input_match = re.search(
            r'["\']action_input["\']\s*:\s*(["\'])([\s\S]*?)\1\s*}?\s*$',
            text.strip(),
        )
        if not action_match or not input_match:
            raise ValueError("Could not recover action JSON")
        action_input = input_match.group(2)
        try:
            action_input = json.loads(f'"{action_input}"')
        except Exception:
            action_input = action_input.replace(r'\n', '\n').replace(r'\"', '"').replace(r"\'", "'")
        return {
            "action": action_match.group(1),
            "action_input": action_input,
        }

    def parse(self, text: str) -> Union[AgentAction, AgentFinish]:
        try:
            return super().parse(text)
        except OutputParserException as exc:
            output = text.strip()
            if not output:
                raise
            if output.startswith(('{', '[', '```')) or '"action"' in output or "'action'" in output:
                try:
                    return self._parse_json_with_repaired_backslashes(output)
                except Exception:
                    raise exc
            return AgentFinish({"output": output}, text)


def create_lenient_structured_chat_agent(
        llm: LanguageModelLike,
        tools: Sequence[BaseTool],
        prompt,
        tools_renderer=render_text_description_and_args,
        *,
        stop_sequence: Union[bool, list[str]] = True):
    missing_vars = {'tools', 'tool_names', 'agent_scratchpad'}.difference(
        prompt.input_variables + list(prompt.partial_variables),
    )
    if missing_vars:
        raise ValueError(f'Prompt missing required variables: {missing_vars}')

    prompt = prompt.partial(
        tools=tools_renderer(list(tools)),
        tool_names=', '.join([tool.name for tool in tools]),
    )
    if stop_sequence:
        stop = ['\nObservation'] if stop_sequence is True else stop_sequence
        llm = llm.bind(stop=stop)

    return (
        RunnablePassthrough.assign(
            agent_scratchpad=lambda x: format_log_to_str(x['intermediate_steps']),
        )
        | prompt
        | llm
        | LenientJSONAgentOutputParser()
    )


def get_react_agent_executor(tools: list[BaseTool], llm: LanguageModelLike, system_message: str,
                             interrupt_before_action: bool, **kwargs):
    prompt = react_agent_prompt
    prompt = prompt.partial(assistant_message=system_message)
    agent = create_lenient_structured_chat_agent(llm, tools, prompt)
    agent_executer = create_agent_executor(agent, tools)
    return agent_executer


def _get_agent_state(input_schema=None):
    if input_schema is None:

        class AgentState(TypedDict):
            # The input string
            input: str
            # The list of previous messages in the conversation
            chat_history: Sequence[BaseMessage]
            # The outcome of a given call to the agent
            # Needs `None` as a valid type, since this is what this will start as
            agent_outcome: Union[AgentAction, AgentFinish, None]
            # List of actions and corresponding observations
            # Here we annotate this with `operator.add` to indicate that operations to
            # this state should be ADDED to the existing values (not overwrite it)
            intermediate_steps: Annotated[list[tuple[AgentAction, str]], operator.add]

    else:

        class AgentState(input_schema):
            # The outcome of a given call to the agent
            # Needs `None` as a valid type, since this is what this will start as
            agent_outcome: Union[AgentAction, AgentFinish, None]
            # List of actions and corresponding observations
            # Here we annotate this with `operator.add` to indicate that operations to
            # this state should be ADDED to the existing values (not overwrite it)
            intermediate_steps: Annotated[list[tuple[AgentAction, str]], operator.add]

    return AgentState


def create_agent_executor(agent_runnable, tools, input_schema=None) -> CompiledStateGraph:
    """This is a helper function for creating a graph that works with LangChain Agents.

    Args:
        agent_runnable (RunnableLike): The agent runnable.
        tools (list): A list of tools to be used by the agent.
        input_schema (dict, optional): The input schema for the agent. Defaults to None.

    Returns:
        The `CompiledStateGraph` object.
    """

    tool_executor = {one.name: one for one in tools}

    state = _get_agent_state(input_schema)

    # Define logic that will be used to determine which conditional edge to go down

    def should_continue(data):
        # If the agent outcome is an AgentFinish, then we return `exit` string
        # This will be used when setting up the graph to define the flow
        if isinstance(data['agent_outcome'], AgentFinish):
            return 'end'
        # Otherwise, an AgentAction is returned
        # Here we return `continue` string
        # This will be used when setting up the graph to define the flow
        else:
            return 'continue'

    def _action_signature(action: AgentAction) -> tuple[str, str]:
        return action.tool, str(action.tool_input)

    def _is_failed_observation(observation: str) -> bool:
        return (
            'invoke tool ' in observation
            or '"error_type"' in observation
            or "'exitcode': 2" in observation
            or '"exitcode": 2' in observation
        )

    def _has_recent_same_failed_action(data, action: AgentAction, max_failures: int = 1) -> bool:
        signature = _action_signature(action)
        failures = 0
        for previous_action, observation in reversed(data.get('intermediate_steps') or []):
            if not isinstance(previous_action, AgentAction):
                continue
            if _action_signature(previous_action) != signature:
                continue
            if _is_failed_observation(str(observation)):
                failures += 1
                if failures >= max_failures:
                    return True
        return False

    def _tool_failure_finish(action: AgentAction) -> AgentFinish:
        message = (
            f"工具 {action.tool} 连续执行失败，已停止重复调用以避免死循环。"
            "这通常不是用户问题，而是工具服务或对象存储/反向代理配置异常。"
            "请检查代码执行器服务、MinIO endpoint/sharepoint、HTTPS 反向代理和容器内配置后再重试。"
        )
        return AgentFinish({"output": message}, message)

    def _format_tool_exception(tool_name: str, exc: Exception) -> str:
        error_text = str(exc)
        error_text = re.sub(r'<[^>]+>', ' ', error_text)
        error_text = re.sub(r'\s+', ' ', error_text).strip()
        if len(error_text) > 800:
            error_text = error_text[:800] + '...'
        return json.dumps({
            "error_type": "tool_invoke_failed",
            "tool": tool_name,
            "message": f"invoke tool {tool_name} failed",
            "detail": error_text,
            "retryable": False,
        }, ensure_ascii=False)

    def run_agent(data, config):
        agent_outcome = agent_runnable.invoke(data, config)
        if isinstance(agent_outcome, AgentAction) and _has_recent_same_failed_action(data, agent_outcome):
            agent_outcome = _tool_failure_finish(agent_outcome)
        return {'agent_outcome': agent_outcome}

    async def arun_agent(data, config):
        agent_outcome = await agent_runnable.ainvoke(data, config)
        if isinstance(agent_outcome, AgentAction) and _has_recent_same_failed_action(data, agent_outcome):
            agent_outcome = _tool_failure_finish(agent_outcome)
        return {'agent_outcome': agent_outcome}

    # Define the function to execute tools
    def execute_tools(data, config):
        # Get the most recent agent_outcome - this is the key added in the `agent` above
        agent_action = data['agent_outcome']
        if not isinstance(agent_action, list):
            agent_action = [agent_action]

        output = []
        for action in agent_action:
            if action.tool not in tool_executor:
                output.append(f"Tool {action.tool} not found in tool executor.")
                continue
            try:
                result = tool_executor[action.tool].invoke(action.tool_input, config)
                output.append(result)
            except Exception as e:
                output.append(_format_tool_exception(action.tool, e))

        return {
            'intermediate_steps': [(action, str(out)) for action, out in zip(agent_action, output)]
        }

    async def aexecute_tools(data, config):
        # Get the most recent agent_outcome - this is the key added in the `agent` above
        agent_action = data['agent_outcome']
        if not isinstance(agent_action, list):
            agent_action = [agent_action]
        output = []
        for action in agent_action:
            if action.tool not in tool_executor:
                output.append(f"Tool {action.tool} not found in tool executor.")
                continue
            try:
                result = await tool_executor[action.tool].ainvoke(action.tool_input, config)
                output.append(result)
            except Exception as e:
                output.append(_format_tool_exception(action.tool, e))

        return {
            'intermediate_steps': [(action, str(out)) for action, out in zip(agent_action, output)]
        }

    # Define a new graph
    workflow = StateGraph(state)

    # Define the two nodes we will cycle between
    workflow.add_node('agent', RunnableCallable(run_agent, arun_agent))
    workflow.add_node('tools', RunnableCallable(execute_tools, aexecute_tools))

    # Set the entrypoint as `agent`
    # This means that this node is the first one called
    workflow.set_entry_point('agent')

    # We now add a conditional edge
    workflow.add_conditional_edges(
        # First, we define the start node. We use `agent`.
        # This means these are the edges taken after the `agent` node is called.
        'agent',
        # Next, we pass in the function that will determine which node is called next.
        should_continue,
        # Finally we pass in a mapping.
        # The keys are strings, and the values are other nodes.
        # END is a special node marking that the graph should finish.
        # What will happen is we will call `should_continue`, and then the output of that
        # will be matched against the keys in this mapping.
        # Based on which one it matches, that node will then be called.
        {
            # If `tools`, then we call the tool node.
            'continue': 'tools',
            # Otherwise we finish.
            'end': END,
        },
    )

    # We now add a normal edge from `tools` to `agent`.
    # This means that after `tools` is called, `agent` node is called next.
    workflow.add_edge('tools', 'agent')

    # Finally, we compile it!
    # This compiles it into a LangChain Runnable,
    # meaning you can use it as you would any other runnable
    return workflow.compile(checkpointer=False)


if __name__ == '__main__':
    pass
