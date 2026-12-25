local tools = require("language_tools")

vim.pack.add({
	"https://www.github.com/nvim-treesitter/nvim-treesitter",
})

require("nvim-treesitter").setup()

vim.api.nvim_create_autocmd("FileType", {
	group = vim.api.nvim_create_augroup("ConfigTreesitter", { clear = true }),
	pattern = tools.parsers,
	callback = function(args)
		if vim.treesitter.language.add(args.match) then
			vim.treesitter.start(args.buf, args.match)
		end
	end,
})
