# Read Alone

只保留孩子画像、新概念第一二册词表、固定音色和视频生成工具。

- [孩子画像](docs/学习档案/孩子画像.md)：收到新错题后，由助手核算并直接更新；保留当前结论、待确认点和下一步重点。
- [词表](words/nce_words.json)：第一册 899 条、第二册 866 条；同目录保存课名和音标配置。
- [视频生成流程](skills/read-alone-next-lesson/SKILL.md)：复用固定音色，检查发音，输出每课一个 MP4。

在已配置工具的 Apple Silicon Mac 上：

```bash
npm ci
npm run video -- --book 1 --lessons 1-5
npm run video -- --book 2 --lessons 61-70
```

最终视频保存在 `/Volumes/SSD/视屏/新概念第一册/` 或 `新概念第二册/`。生成、检查和录制都在独立临时工作区完成，成功后自动清理；需要修正的词由助手继续处理，任务结束后清理临时目录。项目不累积课程产物、review 或 Claude 记录。

`voices/` 只保存当前音色缓存、生成配方与发音校准输入。`src/` 是录制画面的模板，`scripts/` 是生成工具。尚未生成课程时，预览页显示空状态。代码检查：`npm test`、`npm run build`。
