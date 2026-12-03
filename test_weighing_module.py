
from weighing_module import WasteWeighing


weighing = None

try:

    weighing = WasteWeighing()

    print("\nTRASH-In WEIGHING INTEGRATION TEST")
    print("Measurements are provisional.")

    while True:

        print("\n1 - Tin Can")
        print("2 - Plastic Bottle")
        print("Q - Quit")

        choice = input("Choose: ").strip().lower()

        if choice == "q":
            break

        if choice == "1":
            category = "Tin Can"

        elif choice == "2":
            category = "Plastic Bottle"

        else:
            print("Invalid choice.")
            continue

        try:

            input(
                f"\nEmpty the {category} bin. "
                "Press ENTER when ready."
            )

            weighing.tare(category)

            before = weighing.get_stable_weight(
                category
            )

            input(
                "\nGently place one waste item "
                "inside the bin. Press ENTER."
            )

            after = weighing.get_stable_weight(
                category
            )

            difference = after - before

            print("\n" + "=" * 45)
            print("WEIGHT MEASUREMENT RESULT")
            print("=" * 45)

            print(f"Category: {category}")
            print(f"Before: {before:.4f} kg")
            print(f"After: {after:.4f} kg")

            if difference >= 0.001:

                print(
                    f"Approximate item weight: "
                    f"{difference:.3f} kg"
                )

                print(
                    f"Approximate item weight: "
                    f"{difference * 1000:.2f} g"
                )

                print("Measurement accuracy: NOT YET VERIFIED")

            else:

                print("MEASUREMENT FAILED")
                print("No valid positive weight difference.")

        except (RuntimeError, TimeoutError) as error:

            print(f"\nMeasurement failed: {error}")

            print(
                "Mounting or measurement stability "
                "requires further improvement."
            )

except KeyboardInterrupt:

    print("\nTest stopped.")

finally:

    if weighing is not None:
        weighing.close()
