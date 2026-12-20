/** 证明开具与报送盖章只在文案、入口上有差异。 */
export const DOCUMENT_TYPES = {
  certificate: {
    detailTitle: '证明申请详情', resultTitle: '成品证明', uploadTitle: '上传成品证明',
    addAttachment: '上传依据', appendAttachment: '补依据', attachmentAction: '查看依据',
    name: '证明开具', api: '/certificates', noun: '证明', resultAction: '办结材料',
    apply: '申请开具',
    intro: '开具在读证明、实习介绍信等文书。',
    title: '证明标题', recipient: '收文单位', content: '证明正文', extra: '其他要求',
    titleExample: '如：在读证明 / 实习介绍信', recipientExample: '请填写收文单位全称',
    contentExample: '请写明需要证明的具体内容',
    extraExample: '如份数、格式、特殊抬头要求等（选填）'
  },
  submission: {
    detailTitle: '报送盖章申请详情', resultTitle: '报送材料成品', uploadTitle: '上传报送材料成品',
    addAttachment: '上传范本', appendAttachment: '补范本', attachmentAction: '查看范本',
    name: '报送盖章', api: '/submissions', noun: '报送材料', resultAction: '办结材料',
    apply: '申请报送',
    intro: '班级协助向上级单位报送材料或申请加盖上级单位公章，如竞赛材料等',
    title: '报送事项', recipient: '报送单位', content: '描述与要求', extra: '备注',
    titleExample: '如：大学生数学建模竞赛报名材料报送与盖章',
    recipientExample: '如：xx学院学生工作部',
    contentExample: '请说明报送材料、用途及办理要求，如需盖章请写明公章所属单位、盖章位置和截止时间',
    extraExample: '如：需盖章两份、原件交回本人、需在12月25日前完成（选填）'
  }
}
