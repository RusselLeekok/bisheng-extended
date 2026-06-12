import UsersSelect from "@/components/bs-comp/selectComponent/Users";
import { Button } from "@/components/bs-ui/button";
import { useToast } from "@/components/bs-ui/toast/use-toast";
import { getAdminsApi, saveUserGroup, updateUserGroup } from "@/controllers/API/user";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Input } from "../../../components/bs-ui/input";

/**
 * 
 * 用户组编辑&创建接口逻辑
 * 创建 
 * 1.用名字和管理员作为参数 调开源接口创建
 * 编辑
 * 1.用名字调开源接口修改
 * 2.用管理员s调开源接口修改
 * @returns 
 */
export default function EditUserGroup({ data, onBeforeChange, onChange }) {
    const { t } = useTranslation()
    const { toast } = useToast() // 类似于alert

    const [form, setForm] = useState({
        groupName: '',
        adminUser: ''
    })
    /**
     * 用户
     */
    const [selected, setSelected] = useState([])
    const [lockOptions, setLockOptions] = useState([])

    const handleSave = async () => {
        console.log('form', form);

        if (!form.groupName) {
            setForm({ ...form, groupName: data.group_name || '' })
            return toast({ title: t('prompt'), description: t('system.groupNameRequired'), variant: 'error' });
        }
        if (form.groupName.length > 30) {
            setForm({ ...form, groupName: data.group_name || '' })
            return toast({ title: t('prompt'), description: t('system.groupNamePrompt'), variant: 'error' });
        }
        const flag = onBeforeChange(form.groupName)
        if (flag) {
            setForm({ ...form, groupName: '' })
            return toast({ title: t('prompt'), description: t('system.groupNameExists'), variant: 'error' });
        }

        // 过滤系统管理员
        const users = selected.filter(item => !lockOptions.some(id => id === item.value))

        await (data.id ? updateUserGroup(data.id, form, users) : // 修改
            saveUserGroup(form, users)) // 保存

        onChange(true)
    }

    useEffect(() => { // 初始化数据
        setForm({ ...form, groupName: data.group_name })
        async function init() {
            const res = await getAdminsApi()
            const users = data.group_admins?.map(d => ({ label: d.user_name, value: d.user_id })) || []
            const defaultUsers = res.map(d => ({ label: d.user_name, value: d.user_id }))
            setLockOptions(defaultUsers.map(el => el.value))
            setSelected([...defaultUsers, ...users])
        }
        init()
    }, [])

    return <div className="max-w-[630px] mx-auto pt-4 h-[calc(100vh-128px)] overflow-y-auto pb-10 scrollbar-hide">
        <div className="font-bold mt-4">
            <p className="text-xl mb-4">{t('system.groupName')}</p>
            <Input placeholder={t('system.userGroupName')} required value={form.groupName} onChange={(e) => setForm({ ...form, groupName: e.target.value })}></Input>
        </div>
        <div className="font-bold mt-12">
            <p className="text-xl mb-4">{t('system.admins')}</p>
            <div className="">
                <UsersSelect
                    multiple
                    lockedValues={lockOptions}
                    value={selected}
                    onChange={setSelected}
                />
            </div>
        </div>
        <div className="flex justify-center items-center absolute bottom-0 w-[630px] h-[8vh] gap-4 mt-[100px] bg-background-login">
            <Button variant="outline" className="px-16" onClick={onChange}>{t('cancel')}</Button>
            <Button className="px-16" onClick={handleSave}>{t('save')}</Button>
        </div>
    </div>
}
