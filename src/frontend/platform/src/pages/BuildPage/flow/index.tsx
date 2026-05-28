import { checkAppEditPermission, getFlowApi } from "@/controllers/API/flow";
import { flowVersionCompatible } from "@/util/flowCompatible";
import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import Panne from "./Panne";
import useFlowStore from "./flowStore";


export default function FlowPage() {
    // const { flow, setFlow } = useContext(TabsContext);
    const { id: routeId } = useParams();
    const navigate = useNavigate();
    const location = useLocation();

    // useEffect(() => {
    //     if (id && flow?.id !== id) {
    //         // 切换技能重新加载flow数据
    //         getFlowApi(id).then(_flow => setFlow('flow_init', _flow))
    //     }
    // }, [])

    const { flow, setFlow, clearRunCache, clearNotifications } = useFlowStore()
    const [checking, setChecking] = useState(true)

    const replaceDisplayPath = (displayFlowId?: string) => {
        if (!displayFlowId) return;
        const nextPath = `/flow/${displayFlowId}`;
        if (location.pathname !== nextPath) {
            navigate(nextPath, { replace: true });
        }
    }

    const flowInit = async () => {
        if (!routeId) return;
        if (flow && (flow.id === routeId || flow.workflow_code === routeId)) {
            replaceDisplayPath(flow.workflow_code || flow.id);
            setChecking(false);
            return;
        }

        setChecking(true);
        await checkAppEditPermission(routeId, 10)
        
        getFlowApi(routeId).then(f => {
            setChecking(false)
            clearRunCache();

            const displayFlowId = f.workflow_code || f.id;
            replaceDisplayPath(displayFlowId);

            if (f.data) {
                const { data, ..._flow } = f
                return setFlow({
                    ..._flow,
                    nodes: data.nodes,
                    edges: data.edges,
                    viewport: data.viewport
                })
            }
            // default
            setFlow({
                ...f,
                nodes: [],
                edges: [],
                viewport: {
                    x: 0,
                    y: 0,
                    zoom: 1
                },
                version_list: []
            });
        })
    }

    useEffect(() => {
        flowInit()
    }, [routeId])

    useEffect(() => {
        return () => {
            setFlow(null);
            clearRunCache();
            clearNotifications()
        }
    }, [])

    const [copyFlow, preFlow] = useMemo(() => {
        if (flow?.id) {
            // const copyFlow = cloneDeep(flow)
            // 版本兼容
            const newFlow = flowVersionCompatible(flow)
            return [newFlow, JSON.stringify(newFlow || null)] as const
        }
        return []
    }, [flow])

    if (checking) return null

    return (
        <div className="flow-page-positioning">
            {copyFlow && <Panne flow={copyFlow} preFlow={preFlow} />}
        </div>
    );
}
