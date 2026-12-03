from servo_module import WasteSorter


sorter = None

CATEGORIES = {
    "1": "Plastic Bottle",
    "2": "Glass Bottle",
    "3": "Tin Can",
    "4": "Residual Waste",
    "5": "Biodegradable Waste"
}


try:

    print("=" * 50)
    print("TRASH-In SERVO INTEGRATION TEST")
    print("=" * 50)

    print("Rotation servo: Channel 0")
    print("Tilt servo: Channel 15")

    print("\nIMPORTANT:")
    print("Keep the tray empty.")
    print("Keep hands away from moving components.")
    print("Ensure the bins do not obstruct the tray.")

    confirmation = input(
        "\nType RUN when the mechanism is safe: "
    ).strip().upper()

    if confirmation == "RUN":

        sorter = WasteSorter()

        sorter.home()

        while True:

            print("\n" + "=" * 45)
            print("SELECT SORTING CATEGORY")
            print("=" * 45)

            print("1 - Plastic Bottle")
            print("2 - Glass Bottle")
            print("3 - Tin Can")
            print("4 - Residual Waste")
            print("5 - Biodegradable Waste")
            print("Q - Quit")

            choice = input(
                "\nChoose: "
            ).strip().lower()

            if choice == "q":
                break

            if choice not in CATEGORIES:

                print("Invalid choice.")
                continue

            category = CATEGORIES[choice]

            confirmation = input(
                f"Test {category} sorting? "
                "Type Y to continue: "
            ).strip().lower()

            if confirmation != "y":

                print("Movement cancelled.")
                continue

            sorter.sort(category)

            print("\nCheck the actual tray position.")

            result = input(
                "Did the tray move correctly "
                "and return home? (y/n): "
            ).strip().lower()

            if result != "y":

                print("Physical verification failed.")
                print("Inspect the mechanism.")
                break

            print(f"PASS: {category} movement")

    else:

        print("Test cancelled.")


except KeyboardInterrupt:

    print("\nServo test interrupted.")


except Exception as error:

    print(f"\nSERVO TEST ERROR: {error}")


finally:

    if sorter is not None:
        sorter.close()

    print("Servo integration test ended.")
