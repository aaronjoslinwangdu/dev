vim.pack.add({
  "https://www.github.com/nvim-lualine/lualine.nvim",
})

require("lualine").setup({
	options = {
		theme = "jellybeans",
	},
	sections = {
		lualine_a = { "mode" },
		lualine_b = { "branch" },
		lualine_c = {
			{ "filename", shorting_target = 10 },
		},
		lualine_x = {},
		lualine_y = { "filetype" },
		lualine_z = { "lsp_status" },
	},
})
