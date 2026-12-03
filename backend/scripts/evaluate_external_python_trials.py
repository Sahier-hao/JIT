"""兼容已发布的 Python 外部评价运行命令。"""
if __package__:
    from .evaluate_external_trials import main
else:
    from evaluate_external_trials import main


if __name__ == '__main__':
    main()
