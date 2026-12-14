using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace PersonalQuant.Infrastructure.Persistence.Migrations
{
    /// <inheritdoc />
    public partial class ExperimentHoldout : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<int>(
                name: "holdout_periods",
                schema: "research",
                table: "experiments",
                type: "integer",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "pre_registered_params",
                schema: "research",
                table: "experiments",
                type: "jsonb",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "holdout_periods",
                schema: "research",
                table: "experiments");

            migrationBuilder.DropColumn(
                name: "pre_registered_params",
                schema: "research",
                table: "experiments");
        }
    }
}
